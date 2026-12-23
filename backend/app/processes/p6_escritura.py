from __future__ import annotations
import asyncio
import errno
import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.registro import get_logger
from app.core.settings_store import AppSettings, get_app_settings
from app.db.base import in_values, utcnow
from app.db.enums import (
    INSTRUMENTAL_STATUSES,
    ActionType,
    DiscardReason,
    EntityType,
    FileStatus,
    LyricsSource,
    LyricsStatus,
    MessageLevel,
    RunStatus,
    coverage_bucket,
)
from app.db.models import File, FileLyrics, Lyrics, Track
from app.db.session import session_scope
from app.processes.p2_escaneo import MESSAGE_ROOT_UNAVAILABLE
from app.services import avisos_plex, descartes, mundos, presencia
from app.services.etiquetas import (
    EMBEDDED_FORMATS,
    LyricsRewrite,
    TagError,
    UnsupportedFile,
    apply_embedded_policy,
    read_embedded_lyrics,
)
from app.services.historial import record_action
from app.services.letra_incrustada import is_junk
from app.services.lrc import (
    LYDARR_MARK,
    build_lrc,
    content_fingerprint,
    is_instrumental_lrc,
    is_plain_file,
    lyric_destination,
    lyric_paths_for,
    read_lrc_bytes,
    read_lrc_file,
    sort_verses,
    strip_lrc_header,
    unix_newlines,
    validate_lrc,
    without_header,
    write_lrc_atomic,
)
from app.services.mensajes import clear_message, raise_message
from app.services.reciclaje import (
    Discarded,
    RecycleError,
    discard_file,
    set_aside_words,
)
from app.services.rutas import (
    PathValidationError,
    downed_roots,
    link_below_root,
    path_key,
    root_of,
    root_unavailable,
    validate_within_root,
)
from app.services.tareas import report_progress, request_coverage_snapshot, task_run
from app.services.txt_ajeno_nota import note_foreign_txt

log = get_logger("LyricWriter")
TASK_NAME = "write_lyrics"
MESSAGE_WRITE_FAILED = "lyrics_write_failed"
MESSAGE_READ_ONLY = "library_not_writable"
MESSAGE_ROOT_DOWN = MESSAGE_ROOT_UNAVAILABLE
MESSAGE_LYRICS_UNWRITTEN = "lyrics_unwritten"
MESSAGE_FORMAT_CONVERTED = "lyric_format_converted"
_MESSAGE_KEYS = (MESSAGE_WRITE_FAILED, MESSAGE_READ_ONLY, MESSAGE_ROOT_DOWN)


@dataclass
class WriteResult:
    status: RunStatus
    pending: int = 0
    written: int = 0
    unchanged: int = 0
    replaced: int = 0
    recycled: int = 0
    skipped_protected: int = 0
    skipped_no_content: int = 0
    skipped_root_down: int = 0
    skipped_loose: int = 0
    converted_plain: int = 0
    instrumental_cleared: int = 0
    converted_names: list[str] = field(default_factory=list)
    cleared: int = 0
    failed: int = 0
    not_writable: int = 0
    message: str | None = None

    @property
    def is_complete(self) -> bool:
        return self.status is RunStatus.COMPLETE


@dataclass(frozen=True, slots=True)
class _Job:
    link_id: int
    file_id: int
    audio_path: str
    duration_s: float | None
    tag_artist: str | None
    track_title: str | None
    stored_fingerprint: str | None
    stored_path: str | None
    artist: str
    title: str
    album: str | None
    synced_content: str | None
    plain_content: str | None
    source: LyricsSource | None
    original_artist: str | None
    instrumental: bool = False
    removed: bool = False
    lrclib_id: int | None = None
    stored_path_claimed: bool = False


@dataclass
class _Written:
    target: Path | None = None
    fingerprint: str | None = None
    synced: bool = False
    replaced: bool = False
    recycled: Path | None = None
    recycled_from: Path | None = None
    deleted: Path | None = None
    predecessor: Path | None = None
    predecessor_recycled: Path | None = None
    cleared: bool = False
    removed: bool = False
    legacy_marker: bool = False
    valid: bool = True
    issues: tuple[str, ...] = ()
    tags: dict[str, str] = field(default_factory=dict)
    skipped: str | None = None
    unchanged: bool = False
    error: str | None = None
    read_only: bool = False


async def write_pending(
    *,
    file_ids: Sequence[int] | None = None,
    limit: int | None = None,
    replace_manual: bool = False,
    replace_foreign: bool = False,
) -> WriteResult:
    async with task_run(TASK_NAME) as outcome:
        result = await _write_pending(
            file_ids=file_ids,
            limit=limit,
            replace_manual=replace_manual,
            replace_foreign=replace_foreign,
        )
        outcome.report(
            result.status,
            result.message,
            written=result.written,
            pending=result.pending,
        )
    request_turns_after_writing(result)
    await _avisar_de_lo_que_no_llego_al_disco(result)
    await _avisar_de_lo_convertido(result)
    return result


_NOMBRES_EN_EL_AVISO = 5
_LARGO_DE_NOMBRE = 120


def _nombrados(nombres: list[str]) -> str:
    if not nombres:
        return ""
    vistos = [nombre[:_LARGO_DE_NOMBRE] for nombre in nombres[:_NOMBRES_EN_EL_AVISO]]
    resto = len(nombres) - len(vistos)
    cola = f" and {resto} more" if resto else ""
    return f"Changed: {', '.join(vistos)}{cola}."


async def _avisar_de_lo_convertido(result: WriteResult) -> None:
    if not (result.converted_plain or result.instrumental_cleared):
        return
    async with session_scope() as session:
        await raise_message(
            session,
            MESSAGE_FORMAT_CONVERTED,
            level=MessageLevel.INFO,
            detail={
                "detail": f"{result.converted_plain} plain lyric(s) moved from .lrc to .txt and {result.instrumental_cleared} instrumental lyric file(s) were {' '.join(set_aside_words())}. Players show a plain lyric from a .txt file, and an instrumental needs no file. {_nombrados(result.converted_names)}",
                "plain": result.converted_plain,
                "instrumental": result.instrumental_cleared,
                "tracks": [
                    nombre[:_LARGO_DE_NOMBRE]
                    for nombre in result.converted_names[:_NOMBRES_EN_EL_AVISO]
                ],
            },
        )


async def _avisar_de_lo_que_no_llego_al_disco(result: WriteResult) -> None:
    if result.status is not RunStatus.COMPLETE:
        return
    quedan = (
        result.pending
        - result.written
        - result.unchanged
        - result.skipped_protected
        - result.skipped_no_content
        - result.cleared
    )
    async with session_scope() as session:
        if quedan <= 0:
            await clear_message(session, MESSAGE_LYRICS_UNWRITTEN)
            return
        await raise_message(
            session,
            MESSAGE_LYRICS_UNWRITTEN,
            level=MessageLevel.WARNING,
            detail={"pending": quedan},
        )


async def _write_pending(
    *,
    file_ids: Sequence[int] | None,
    limit: int | None,
    replace_manual: bool,
    replace_foreign: bool = False,
) -> WriteResult:
    result = WriteResult(status=RunStatus.COMPLETE)
    jobs, result.skipped_loose = await _collect(file_ids=file_ids, limit=limit)
    result.pending = len(jobs)
    if result.skipped_loose:
        log.info(
            "%d pending lyric(s) not written: their files are loose in Lidarr's folders, and get their lyric once Lidarr catalogues them or they move to your own collection",
            result.skipped_loose,
        )
    caidas = await asyncio.to_thread(_downed_roots, jobs)
    if caidas:
        result.status = RunStatus.INCOMPLETE
        result.message = MESSAGE_ROOT_DOWN
    primero: _Written | None = None
    tratados: list[int] = []
    for job in jobs:
        if _root_is_down(job.audio_path, caidas):
            result.skipped_root_down += 1
            continue
        tratados.append(job.file_id)
        written = await asyncio.to_thread(
            _write_one, job, replace_manual, replace_foreign
        )
        await _apply(job, written, result)
        if written.error is not None:
            result.status = RunStatus.INCOMPLETE
            if primero is None:
                primero = written
    message_key = None
    if result.skipped_root_down:
        message_key = MESSAGE_ROOT_DOWN
    elif result.not_writable:
        message_key = MESSAGE_READ_ONLY
    elif result.failed:
        message_key = MESSAGE_WRITE_FAILED
    if primero is not None and message_key != MESSAGE_ROOT_DOWN:
        result.message = _resumen(result, primero)
    await _anotar_txt_ajenos(tratados)
    return await _finish(result, message_key=message_key)


async def _anotar_txt_ajenos(file_ids: list[int]) -> None:
    try:
        hallados = await note_foreign_txt(file_ids)
    except Exception:
        log.exception("Could not check for other lyric files beside the ones written")
        return
    if hallados:
        log.info(
            "%d lyric file(s) not written by Lydarr sit beside the lyrics just written: listed in Problem files",
            hallados,
        )


def _downed_roots(jobs: Sequence[_Job]) -> set[str]:
    raices = {root for job in jobs if (root := root_of(job.audio_path)) is not None}
    caidas = set()
    for raiz in sorted(raices):
        motivo = root_unavailable(raiz)
        if motivo is not None:
            log.warning("Not writing under %s because %s", raiz, motivo)
            caidas.add(raiz)
    return caidas


def _root_is_down(path: str, caidas: set[str]) -> bool:
    raiz = root_of(path)
    return raiz is not None and raiz in caidas


async def _collect(
    *, file_ids: Sequence[int] | None, limit: int | None
) -> tuple[list[_Job], int]:
    async with session_scope() as session:
        sueltas = await session.execute(
            update(FileLyrics)
            .where(
                FileLyrics.pending_write.is_(True),
                FileLyrics.lyrics_id.in_(
                    select(Lyrics.id).where(
                        Lyrics.source.is_(None),
                        Lyrics.status == LyricsStatus.NOT_FOUND,
                        Lyrics.synced_content.is_(None),
                        Lyrics.plain_content.is_(None),
                    )
                ),
                or_(FileLyrics.retire_file.is_(False), FileLyrics.lrc_path.is_(None)),
            )
            .values(pending_write=False, retire_file=False)
        )
        if sueltas.rowcount:
            log.info(
                "%d pending lyric link(s) had nothing to write and were released",
                sueltas.rowcount,
            )
        query = (
            select(FileLyrics, File, Lyrics)
            .join(File, FileLyrics.file_id == File.id)
            .join(Lyrics, FileLyrics.lyrics_id == Lyrics.id)
            .where(
                FileLyrics.pending_write.is_(True),
                or_(
                    Lyrics.source.is_not(None),
                    Lyrics.status.in_(INSTRUMENTAL_STATUSES),
                    and_(
                        Lyrics.status == LyricsStatus.NOT_FOUND,
                        FileLyrics.lrc_path.is_not(None),
                    ),
                ),
                File.status == FileStatus.PRESENT,
            )
        )
        if file_ids is not None:
            query = query.where(in_values(File.id, file_ids))
        if limit is not None:
            query = query.limit(limit)
        jobs: list[_Job] = []
        sueltos = 0
        for link, item, lyric in await session.execute(query):
            if not mundos.in_lookup_scope(item.path, item.catalog_status, manual=True):
                sueltos += 1
                continue
            track_title = None
            if item.track_id is not None:
                track = await session.get(Track, item.track_id)
                track_title = track.title if track is not None else None
            jobs.append(
                _Job(
                    link_id=link.id,
                    file_id=item.id,
                    audio_path=item.path,
                    duration_s=item.duration_s,
                    tag_artist=item.tag_artist,
                    track_title=track_title or item.tag_title,
                    stored_fingerprint=link.content_hash,
                    stored_path=link.lrc_path,
                    stored_path_claimed=await _reclamada(
                        session, link.lrc_path, item.path
                    ),
                    artist=lyric.artist,
                    title=lyric.title,
                    album=lyric.album,
                    synced_content=lyric.synced_content,
                    plain_content=lyric.plain_content,
                    source=lyric.source,
                    original_artist=lyric.original_artist,
                    instrumental=coverage_bucket(lyric.status) == "instrumental",
                    removed=link.retire_file,
                    lrclib_id=lyric.lrclib_id
                    if lyric.source is LyricsSource.LRCLIB
                    else None,
                )
            )
        return (jobs, sueltos)


def _write_one(job: _Job, replace_manual: bool, replace_foreign: bool) -> _Written:
    settings = get_app_settings()
    body, synced = _choose_body(job)
    if body is not None and synced:
        body = sort_verses(body)
    target = lyric_destination(
        job.audio_path,
        has_synced=bool(job.synced_content),
        has_plain=bool(job.plain_content),
        instrumental=job.instrumental,
    )
    previous = _predecessor(job, target)
    if body is None or target is None:
        sin_archivo = job.instrumental or job.removed
        if sin_archivo and previous is not None:
            return _clear_previous(
                job, previous, replace_manual, replace_foreign, settings
            )
        if sin_archivo and job.stored_path is not None:
            return _Written(cleared=True)
        return _Written(skipped="no_content")
    if target.is_symlink():
        log.info("Not writing %s: it is a link to another file", target)
        return _Written(skipped="external", target=target)
    enlace = link_below_root(target)
    if enlace is not None:
        log.info("Not writing %s: %s is a link to another folder", target, enlace)
        return _Written(skipped="external", target=target)
    try:
        resolved = validate_within_root(target)
    except PathValidationError as error:
        log.error("Not writing %s: %s", target, error)
        return _Written(error=str(error), target=target)
    text = (
        body.strip("\n") + "\n"
        if is_plain_file(target)
        else build_lrc(
            body,
            artist=job.tag_artist or job.artist,
            title=job.track_title or job.title,
            album=job.album,
            duration_s=job.duration_s,
            by=settings.lrc_by_tag or _credit_for(job.source),
            original_artist=job.original_artist,
            lrclib_id=job.lrclib_id,
        )
    )
    normalizing = _only_line_endings_differ(resolved, text)
    identico = not normalizing and _same_on_disk(resolved, text)
    guard = (
        None
        if normalizing or identico
        else _guard_existing(
            resolved,
            job,
            replace_manual,
            replace_foreign,
            settings,
            _fingerprint_of(job, target),
        )
    )
    if guard is None and previous is not None:
        guard = _guard_existing(
            previous,
            job,
            replace_manual,
            replace_foreign,
            settings,
            job.stored_fingerprint,
        )
        if guard is not None and (not _beside(previous, job)):
            log.info(
                "Leaving the lyric file left behind (%s): %s", guard.skipped, previous
            )
            guard, previous = (None, None)
    if guard is not None:
        log.info("Keeping the existing .lrc (%s): %s", guard.skipped, resolved)
        return guard
    if normalizing:
        log.info("Rewriting with Unix line endings, same content: %s", resolved)
    recycled = None
    recycled_from = None
    deleted = None
    reemplazado = False
    if (
        presencia.presence(resolved) is not presencia.Presence.ABSENT
        and (not normalizing)
        and (not identico)
    ):
        try:
            recycled = discard_file(resolved).to
            recycled_from = resolved if recycled is not None else None
            deleted = resolved if recycled is None else None
            reemplazado = True
        except RecycleError as error:
            log.error("Not replacing %s, recycling failed: %s", resolved, error)
            return _Written(
                error="the lyric file already there could not be set aside",
                target=target,
                recycled=error.destination,
                recycled_from=resolved if error.destination is not None else None,
            )
    if not identico:
        try:
            write_lrc_atomic(resolved, text)
        except OSError as error:
            if isinstance(error, PermissionError) or error.errno == errno.EROFS:
                log.error(
                    "Library is read-only, could not write %s: %s", resolved, error
                )
                return _Written(
                    error="the library is read-only",
                    read_only=True,
                    target=target,
                    recycled=recycled,
                    recycled_from=recycled_from,
                )
            log.error("Write failed for %s: %s", resolved, error)
            return _Written(
                error=error.strerror or str(error),
                target=target,
                recycled=recycled,
                recycled_from=recycled_from,
            )
    document = read_lrc_file(resolved)
    if document is None:
        log.error("Wrote %s but cannot read it back; not recording the write", resolved)
        return _Written(
            error="it could not be read back after writing",
            target=target,
            recycled=recycled,
            recycled_from=recycled_from,
        )
    validation = validate_lrc(
        document,
        duration_s=job.duration_s,
        title=job.track_title,
        artist=job.tag_artist or job.artist,
        encoding_ok=True,
        line_endings_ok=True,
    )
    retirado = _recycle_previous(previous)
    if identico:
        log.info("Already up to date, not rewritten: %s", resolved)
    else:
        log.info(
            "Wrote %s lyric (%d lines)%s -> %s",
            "synced" if synced else "plain",
            len(document.lines),
            " replacing the previous one" if reemplazado else "",
            resolved,
        )
    if not validation.valid:
        log.warning(
            "The written %s failed validation and was kept, not deleted; it is listed in Problem files: %s - %s",
            resolved.suffix or "file",
            resolved.name,
            "; ".join(validation.issues),
        )
    return _Written(
        target=resolved,
        fingerprint=content_fingerprint(unix_newlines(text)),
        synced=synced,
        replaced=reemplazado,
        recycled=recycled,
        recycled_from=recycled_from,
        deleted=deleted,
        unchanged=identico,
        valid=validation.valid,
        issues=validation.issues,
        tags=dict(document.tags),
        predecessor=previous if retirado is not None else None,
        predecessor_recycled=retirado.to if retirado is not None else None,
    )


def _predecessor(job: _Job, target: Path | None) -> Path | None:
    if job.stored_path is None:
        return None
    previous = Path(job.stored_path)
    if target is not None and path_key(previous) == path_key(target):
        return None
    if not _beside(previous, job) and (
        not is_plain_file(previous) or job.stored_path_claimed
    ):
        return None
    if (
        previous.is_symlink()
        or presencia.presence(previous) is presencia.Presence.ABSENT
    ):
        return None
    return previous


async def _reclamada(session: AsyncSession, escrita: str | None, audio: str) -> bool:
    if escrita is None or not is_plain_file(escrita):
        return False
    vieja = Path(escrita)
    if path_key(vieja.with_suffix("")) == path_key(Path(audio).with_suffix("")):
        return False
    carpeta = path_key(vieja.parent)
    tallo = path_key(vieja.with_suffix(""))
    presentes = await session.scalars(
        select(File.path_lower).where(
            File.status == FileStatus.PRESENT,
            File.path_lower.startswith(f"{carpeta}/", autoescape=True),
        )
    )
    return any(
        (
            path_key(Path(ruta).with_suffix("")) == tallo
            for ruta in presentes
            if path_key(Path(ruta).parent) == carpeta
        )
    )


def _beside(path: Path, job: _Job) -> bool:
    return path_key(path) in {
        path_key(ruta) for ruta in lyric_paths_for(job.audio_path)
    }


def _fingerprint_of(job: _Job, target: Path) -> str | None:
    if job.stored_path is not None and path_key(job.stored_path) == path_key(target):
        return job.stored_fingerprint
    return None


def _recycle_previous(previous: Path | None) -> Discarded | None:
    if previous is None:
        return None
    try:
        return discard_file(validate_within_root(previous))
    except (PathValidationError, RecycleError) as error:
        log.error("Could not set aside the previous lyric file %s: %s", previous, error)
        return None


def _clear_previous(
    job: _Job,
    previous: Path,
    replace_manual: bool,
    replace_foreign: bool,
    settings: AppSettings,
) -> _Written:
    guard = _guard_existing(
        previous, job, replace_manual, replace_foreign, settings, job.stored_fingerprint
    )
    if guard is not None:
        log.info("Keeping the existing lyric file (%s): %s", guard.skipped, previous)
        return guard
    documento = read_lrc_file(previous)
    marcador = documento is not None and is_instrumental_lrc(documento)
    retirado = _recycle_previous(previous)
    if retirado is None:
        return _Written(
            error="the lyric file already there could not be set aside", target=previous
        )
    if job.removed:
        log.info("Lyric removed in Review, so its lyric file was retired: %s", previous)
    else:
        log.info("Instrumental, so its lyric file was retired: %s", previous)
    return _Written(
        cleared=True,
        removed=job.removed,
        predecessor=previous,
        predecessor_recycled=retirado.to,
        legacy_marker=marcador,
    )


def _choose_body(job: _Job) -> tuple[str | None, bool]:
    if job.instrumental:
        return (None, False)
    if job.synced_content:
        return (job.synced_content, True)
    if job.plain_content:
        return (job.plain_content, False)
    return (None, False)


def _same_on_disk(target: Path, text: str) -> bool:
    actual = read_lrc_bytes(target)
    return actual is not None and actual == text.encode("utf-8")


def _only_line_endings_differ(target: Path, text: str) -> bool:
    crudo = read_lrc_bytes(target)
    if crudo is None:
        return False
    try:
        actual = crudo.decode("utf-8")
    except UnicodeDecodeError:
        return False
    if actual == text:
        return False

    def unix(texto: str) -> str:
        return texto.replace("\r\n", "\n").replace("\r", "\n")

    if is_plain_file(target):
        return unix(actual) == unix(text)
    if "\r" not in actual:
        return False
    return unix(strip_lrc_header(actual)) == unix(strip_lrc_header(text))


def _guard_existing(
    target: Path,
    job: _Job,
    replace_manual: bool,
    replace_foreign: bool,
    settings: AppSettings,
    stored_fingerprint: str | None,
) -> _Written | None:
    hay = presencia.presence(target)
    if hay is presencia.Presence.UNKNOWN:
        return _Written(error=f"{target} cannot be read", target=target)
    if hay is presencia.Presence.ABSENT:
        return None
    if job.source is LyricsSource.MANUAL and (not replace_manual):
        return _Written(skipped="manual")
    current = read_lrc_bytes(target)
    if current is None:
        return _Written(skipped="external")
    fingerprint = content_fingerprint(current.decode("utf-8", errors="replace"))
    edited_outside = (
        stored_fingerprint is not None and fingerprint != stored_fingerprint
    )
    unknown_origin = stored_fingerprint is None
    foreign = edited_outside or unknown_origin
    protecting = settings.external_edit_policy == "protect"
    if foreign and protecting and (not replace_manual) and (not replace_foreign):
        return _Written(skipped="external")
    if (
        unknown_origin
        and is_plain_file(target)
        and (not replace_manual)
        and (not replace_foreign)
    ):
        return _Written(skipped="external")
    if (
        job.source is LyricsSource.MANUAL_EXTERNAL
        and protecting
        and (not replace_manual)
    ):
        return _Written(skipped="external")
    return None


def _soltar(link: FileLyrics, job: _Job) -> None:
    if link.retire_file and (not job.removed):
        return
    link.pending_write = False
    link.retire_file = False


async def _apply(job: _Job, written: _Written, result: WriteResult) -> None:
    async with session_scope() as session:
        link = await session.get(FileLyrics, job.link_id)
        item = await session.get(File, job.file_id)
        if link is None or item is None:
            return
        if written.skipped is not None:
            _count_skip(written.skipped, result)
            _soltar(link, job)
            return
        if written.error is not None:
            if written.read_only:
                result.not_writable += 1
            else:
                result.failed += 1
            if written.recycled is not None and written.recycled_from is not None:
                await descartes.record(
                    session,
                    origin=str(written.recycled_from),
                    destination=written.recycled,
                    reason=DiscardReason.REPLACED,
                    file_id=job.file_id,
                )
            return
        if written.predecessor is not None:
            await _record_predecessor(session, job, written)
            if written.predecessor_recycled is not None:
                result.recycled += 1
            if written.legacy_marker:
                result.instrumental_cleared += 1
                result.converted_names.append(Path(written.predecessor).stem)
            elif (
                written.predecessor is not None
                and written.target is not None
                and (not is_plain_file(written.predecessor))
            ):
                result.converted_plain += 1
                result.converted_names.append(Path(written.target).stem)
        if written.cleared:
            result.cleared += 1
            link.lrc_path = None
            link.lrc_path_lower = None
            link.content_hash = None
            link.lrc_tool = None
            link.lrc_tool_version = None
            link.lrc_tags = None
            _soltar(link, job)
            item.has_lrc = False
            item.lrc_synced = None
            item.lrc_valid = None
            item.lrc_issues = None
            await avisos_plex.note_folder(session, item.path)
            return
        assert written.target is not None
        link.lrc_path = str(written.target)
        link.lrc_path_lower = path_key(written.target)
        link.content_hash = written.fingerprint
        if not written.unchanged:
            link.written_at = utcnow()
        _soltar(link, job)
        link.lrc_tool = written.tags.get("re")
        link.lrc_tool_version = written.tags.get("ve")
        link.lrc_tags = written.tags or None
        item.has_lrc = True
        item.lrc_synced = written.synced
        item.lrc_valid = written.valid
        item.lrc_issues = list(written.issues) or None
        if written.unchanged:
            result.unchanged += 1
            return
        result.written += 1
        await avisos_plex.note_folder(session, item.path)
        if written.replaced:
            result.replaced += 1
            if written.recycled is not None:
                result.recycled += 1
        await record_action(
            session,
            ActionType.LYRICS_REPLACED
            if written.replaced
            else ActionType.LYRICS_WRITTEN,
            entity_type=EntityType.FILE,
            entity_id=job.file_id,
            detail={
                "lrc_path": str(written.target),
                "synced": written.synced,
                "source": job.source.value if job.source else None,
                "recycled_to": str(written.recycled) if written.recycled else None,
                "valid": written.valid,
                "issues": list(written.issues) or None,
            },
        )
        if written.recycled is not None:
            await record_action(
                session,
                ActionType.LRC_RECYCLED,
                entity_type=EntityType.FILE,
                entity_id=job.file_id,
                detail={"moved_to": str(written.recycled)},
            )
            await descartes.record(
                session,
                origin=str(written.recycled_from or written.target),
                destination=written.recycled,
                reason=DiscardReason.REPLACED,
                file_id=job.file_id,
            )
        elif written.deleted is not None:
            await record_action(
                session,
                ActionType.LRC_DELETED,
                entity_type=EntityType.FILE,
                entity_id=job.file_id,
                detail={"path": str(written.deleted), "reason": "replaced"},
            )


async def _record_predecessor(
    session: AsyncSession, job: _Job, written: _Written
) -> None:
    assert written.predecessor is not None
    motivo = (
        DiscardReason.REMOVED
        if written.removed
        else DiscardReason.INSTRUMENTAL
        if written.cleared
        else DiscardReason.FORMAT_CHANGED
    )
    if written.predecessor_recycled is None:
        await record_action(
            session,
            ActionType.LRC_DELETED,
            entity_type=EntityType.FILE,
            entity_id=job.file_id,
            detail={"path": str(written.predecessor), "reason": motivo},
        )
        return
    await record_action(
        session,
        ActionType.LRC_RECYCLED,
        entity_type=EntityType.FILE,
        entity_id=job.file_id,
        detail={"moved_to": str(written.predecessor_recycled), "reason": motivo},
    )
    await descartes.record(
        session,
        origin=str(written.predecessor),
        destination=written.predecessor_recycled,
        reason=motivo,
        file_id=job.file_id,
    )


def _count_skip(reason: str, result: WriteResult) -> None:
    match reason:
        case "manual" | "external":
            result.skipped_protected += 1
        case _:
            result.skipped_no_content += 1


def _resumen(result: WriteResult, primero: _Written) -> str:
    donde = f" First one: {primero.target}" if primero.target is not None else ""
    if result.not_writable:
        return f"Lydarr could not write {result.not_writable} lyric file(s): the library is read-only.{donde}"
    return (
        f"{result.failed} lyric file(s) could not be written: {primero.error}.{donde}"
    )


async def _finish(result: WriteResult, *, message_key: str | None) -> WriteResult:
    async with session_scope() as session:
        for key in _MESSAGE_KEYS:
            if key == message_key:
                await raise_message(
                    session,
                    key,
                    level=MessageLevel.WARNING,
                    detail={"detail": result.message, "failed": result.failed},
                )
            else:
                await clear_message(session, key)
    return result


TASK_EMBEDDED = "embedded_lyrics"
_EMBEDDED_EXTENSIONS = tuple(EMBEDDED_FORMATS)
_EMBEDDED_NAMES = (
    ", ".join(list(EMBEDDED_FORMATS.values())[:-1])
    + f" or {list(EMBEDDED_FORMATS.values())[-1]}"
)


@dataclass
class EmbeddedResult:
    status: RunStatus
    checked: int = 0
    changed: int = 0
    removed: int = 0
    replaced: int = 0
    unchanged: int = 0
    skipped_root_down: int = 0
    skipped_linked: int = 0
    skipped_unsupported: int = 0
    failed: int = 0
    message: str | None = None


class _Enlazado(Exception):
    pass


@dataclass(frozen=True, slots=True)
class _EmbeddedJob:
    file_id: int
    path: str
    resolved: bool
    lydarr_text: str | None
    key: str


async def apply_embedded_lyrics(
    *, file_ids: Sequence[int] | None = None
) -> EmbeddedResult:
    from app.processes import p2_escaneo

    result = EmbeddedResult(status=RunStatus.COMPLETE)
    policy = get_app_settings().embedded_lyrics
    async with task_run([TASK_EMBEDDED, p2_escaneo.TASK_NAME, TASK_NAME]) as outcome:
        if policy != "keep":
            await _apply_embedded(policy, file_ids, result)
        outcome.report(
            result.status,
            result.message,
            checked=result.checked,
            changed=result.changed,
            removed=result.removed,
            replaced=result.replaced,
            skipped_linked=result.skipped_linked,
            skipped_unsupported=result.skipped_unsupported,
            failed=result.failed,
        )
    return result


async def _apply_embedded(
    policy: str, file_ids: Sequence[int] | None, result: EmbeddedResult
) -> None:
    jobs = await _embedded_jobs(policy, file_ids)
    caidas = await asyncio.to_thread(downed_roots)
    for indice, job in enumerate(jobs, start=1):
        report_progress(
            TASK_EMBEDDED, phase="Embedded lyrics", current=indice, total=len(jobs)
        )
        raiz = root_of(job.path)
        if raiz is None or raiz in caidas:
            result.skipped_root_down += 1
            continue
        result.checked += 1
        try:
            hecho = await asyncio.to_thread(_rewrite_embedded, job, policy)
        except _Enlazado:
            log.info("Embedded lyrics left alone in %s: it is hard-linked", job.path)
            result.skipped_linked += 1
            continue
        except UnsupportedFile as error:
            log.info("Embedded lyrics left alone in %s: %s", job.path, error)
            await _mark_embedded(job)
            result.skipped_unsupported += 1
            continue
        except (TagError, PathValidationError, OSError) as error:
            log.warning("Embedded lyrics not changed in %s: %s", job.path, error)
            result.failed += 1
            continue
        await _record_embedded(job, policy, hecho, result)
    if result.failed or result.skipped_root_down:
        result.status = RunStatus.INCOMPLETE
        result.message = f"{result.failed} file(s) could not be changed and {result.skipped_root_down} were skipped because their root is down; they are tried again on the next run."
    if result.skipped_linked:
        enlazados = f"{result.skipped_linked} file(s) were left alone because they are hard-linked to another copy, usually the one in your downloads that is still seeding: changing them would change that copy too."
        result.message = " ".join(filter(None, (result.message, enlazados)))
    if result.skipped_unsupported:
        formato = f"{result.skipped_unsupported} file(s) were left alone because Lydarr cannot open them as {_EMBEDDED_NAMES}; the logs name them."
        result.message = " ".join(filter(None, (result.message, formato)))


async def _mark_embedded(job: _EmbeddedJob) -> None:
    async with session_scope() as session:
        item = await session.get(File, job.file_id)
        if item is not None:
            item.embedded_lyrics_applied = job.key


@dataclass(frozen=True, slots=True)
class _EmbeddedCandidate:
    job: _EmbeddedJob
    applied: str | None
    has_embedded: bool
    junk: bool


async def _embedded_candidates(
    session: AsyncSession, policy: str, file_ids: Sequence[int] | None = None
) -> list[_EmbeddedCandidate]:
    query = (
        select(File, Lyrics)
        .outerjoin(FileLyrics, FileLyrics.file_id == File.id)
        .outerjoin(Lyrics, FileLyrics.lyrics_id == Lyrics.id)
        .where(
            File.status == FileStatus.PRESENT, File.extension.in_(_EMBEDDED_EXTENSIONS)
        )
    )
    if file_ids is not None:
        query = query.where(in_values(File.id, file_ids))
    candidatos: list[_EmbeddedCandidate] = []
    for item, lyric in await session.execute(query):
        if not mundos.in_lookup_scope(item.path, item.catalog_status, manual=True):
            continue
        bucket = coverage_bucket(lyric.status) if lyric is not None else "none"
        resolved = bucket in ("synced", "plain", "instrumental")
        texto = None
        if lyric is not None and bucket == "synced":
            texto = without_header(lyric.synced_content or "") or None
        elif lyric is not None and bucket == "plain":
            texto = lyric.plain_content
        regla = policy if resolved else "junk"
        ajustes = get_app_settings()
        umbrales = f"{ajustes.embedded_lyrics_min_chars}|{ajustes.lrc_max_size_kb}"
        clave = content_fingerprint(f"{regla}|{resolved}|{umbrales}|{texto or ''}")
        candidatos.append(
            _EmbeddedCandidate(
                job=_EmbeddedJob(item.id, item.path, resolved, texto, clave),
                applied=item.embedded_lyrics_applied,
                has_embedded=item.has_embedded_lyrics,
                junk=item.embedded_lyrics_junk,
            )
        )
    return candidatos


async def _embedded_jobs(
    policy: str, file_ids: Sequence[int] | None
) -> list[_EmbeddedJob]:
    async with session_scope() as session:
        return [
            candidato.job
            for candidato in await _embedded_candidates(session, policy, file_ids)
            if candidato.applied != candidato.job.key
        ]


async def embedded_preview(session: AsyncSession, policy: str) -> dict[str, int]:
    cuentas = {"with_lyric": 0, "junk_only": 0, "untouched": 0}
    for candidato in await _embedded_candidates(session, policy):
        algo_dentro = candidato.has_embedded or candidato.junk
        if candidato.job.resolved and (algo_dentro or policy == "replace"):
            cuentas["with_lyric"] += 1
        elif not candidato.job.resolved and algo_dentro:
            cuentas["junk_only"] += 1
        else:
            cuentas["untouched"] += 1
    return cuentas


async def mark_embedded_as_seen(session: AsyncSession, policy: str) -> int:
    marcados = 0
    for candidato in await _embedded_candidates(session, policy):
        if candidato.applied == candidato.job.key:
            continue
        item = await session.get(File, candidato.job.file_id)
        if item is not None:
            item.embedded_lyrics_applied = candidato.job.key
            marcados += 1
    return marcados


def _rewrite_embedded(job: _EmbeddedJob, policy: str) -> LyricsRewrite:
    ruta = Path(job.path)
    if ruta.is_symlink():
        raise TagError("it is a link to another file")
    validate_within_root(ruta)
    if ruta.stat().st_nlink > 1:
        raise _Enlazado
    return apply_embedded_policy(
        ruta, policy=policy, resolved=job.resolved, lydarr_text=job.lydarr_text
    )


async def _record_embedded(
    job: _EmbeddedJob, policy: str, hecho: LyricsRewrite, result: EmbeddedResult
) -> None:
    async with session_scope() as session:
        item = await session.get(File, job.file_id)
        if item is None:
            return
        item.embedded_lyrics_applied = job.key
        if not hecho.changed:
            result.unchanged += 1
            return
        try:
            quedan = await asyncio.to_thread(read_embedded_lyrics, job.path)
            item.size = (await asyncio.to_thread(os.stat, job.path)).st_size
        except (TagError, OSError) as error:
            log.warning("Could not read back %s after writing: %s", job.path, error)
            quedan = None
            item.embedded_lyrics_applied = None
        if quedan is not None:
            item.has_embedded_lyrics = any(
                (campo.shown and (not is_junk(campo.text)) for campo in quedan)
            )
            item.embedded_lyrics_junk = any((is_junk(campo.text) for campo in quedan))
        result.changed += 1
        if hecho.written:
            result.replaced += 1
        else:
            result.removed += 1
        await record_action(
            session,
            ActionType.EMBEDDED_LYRICS_CHANGED,
            entity_type=EntityType.FILE,
            entity_id=job.file_id,
            detail={
                "path": job.path,
                "setting": policy,
                "written": hecho.written,
                "removed": [
                    {"key": campo.key, "text": campo.text} for campo in hecho.removed
                ],
            },
        )


def request_turns_after_writing(result: WriteResult) -> None:
    cambiados = result.written + result.cleared
    if cambiados:
        request_coverage_snapshot(f"{cambiados} lyric file(s) written or retired")
    _pedir_letra_incrustada(cambiados)
    avisos_plex.request_notify(cambiados)


def _pedir_letra_incrustada(written: int) -> None:
    if not written or get_app_settings().embedded_lyrics == "keep":
        return
    from app.core.planificador import get_scheduler

    get_scheduler().pedir_turno(
        TASK_EMBEDDED, motivo=f"{written} lyric file(s) written"
    )


__all__ = [
    "request_turns_after_writing",
    "MESSAGE_FORMAT_CONVERTED",
    "TASK_EMBEDDED",
    "apply_embedded_lyrics",
    "MESSAGE_READ_ONLY",
    "MESSAGE_ROOT_DOWN",
    "MESSAGE_WRITE_FAILED",
    "TASK_NAME",
    "WriteResult",
    "write_pending",
]
_CREDITS: dict[LyricsSource, str] = {
    LyricsSource.LRCLIB: "LRCLIB",
    LyricsSource.IMPORT: "LRCLIB",
    LyricsSource.MANUAL: LYDARR_MARK,
    LyricsSource.MANUAL_EXTERNAL: LYDARR_MARK,
}


def _credit_for(source: LyricsSource | None) -> str:
    return _CREDITS.get(source, LYDARR_MARK) if source else LYDARR_MARK
