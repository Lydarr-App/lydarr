from __future__ import annotations
import asyncio
from pathlib import Path
from typing import Any, Literal
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings
from app.db.base import utcnow
from app.db.enums import (
    HUMAN_SOURCES,
    ActionType,
    EntityType,
    FileStatus,
    LyricsSource,
    LyricsStatus,
)
from app.db.models import File, FileLyrics, Lyrics
from app.processes import p6_escritura
from app.processes.p4_letras import rejected_ids
from app.services import lrc_ajeno
from app.services.historial import record_action
from app.services.lrc import (
    ISSUE_DENSITY,
    ISSUE_EXCEEDS_DURATION,
    ISSUE_UNORDERED,
    LrcDocument,
    acceptance_fingerprint,
    build_lrc,
    lrc_path_for,
    lrc_present,
    lyric_file_for,
    parse_lrc,
    parse_plain,
    read_lrc_detail,
    readable_lrc,
    strip_lrc_header,
    txt_path_for,
    validate_lrc,
)
from app.services.mundos import in_lookup_scope
from app.services.normalizacion import (
    artist_matches,
    normalize_text,
    normalize_title,
    title_matches,
)
from app.services.pasadas import search_files
from app.services.reciclaje import RecycleError, discard_file, discard_text
from app.services.rutas import PathValidationError, path_key, validate_within_root
from app.services.tareas import TaskBusy

log = get_logger("LyricCompare")
Decision = Literal["keep_file", "use_lydarr", "discard_and_search"]
TIMING_ISSUES = frozenset({ISSUE_UNORDERED, ISSUE_EXCEEDS_DURATION, ISSUE_DENSITY})


class CompareError(Exception):
    pass


class DowngradeNotConfirmed(CompareError):
    pass


_CALIDAD = {LyricsStatus.SYNCED: 2, LyricsStatus.PLAIN: 1}
_NOMBRE_CALIDAD = {2: "synced", 1: "plain", 0: "none"}


def _calidad_guardada(lyric: Lyrics) -> int:
    if lyric.synced_content:
        return 2
    return 1 if lyric.plain_content else 0


def _bajada(lyric: Lyrics | None, estado: LyricsStatus) -> tuple[str, str] | None:
    if lyric is None:
        return None
    antes, despues = (_calidad_guardada(lyric), _CALIDAD.get(estado, 0))
    if despues >= antes:
        return None
    return (_NOMBRE_CALIDAD[antes], _NOMBRE_CALIDAD[despues])


def can_search_again(item: File | None) -> bool:
    return bool(
        item is not None
        and in_lookup_scope(item.path, item.catalog_status, manual=True)
    )


def can_choose_another(lyric: Lyrics | None, item: File | None) -> bool:
    return (
        lyric is not None
        and lyric.source not in HUMAN_SOURCES
        and (item is not None)
        and (item.status is FileStatus.PRESENT)
        and can_search_again(item)
    )


async def lyric_can_be_chosen(session: AsyncSession, lyric: Lyrics | None) -> bool:
    if lyric is None or lyric.source in HUMAN_SOURCES:
        return False
    archivos = await session.scalars(
        select(File)
        .join(FileLyrics, FileLyrics.file_id == File.id)
        .where(FileLyrics.lyrics_id == lyric.id, File.status == FileStatus.PRESENT)
    )
    return any((can_choose_another(lyric, archivo) for archivo in archivos))


def accepted_but_invalid(item: File | None) -> bool:
    return bool(
        item is not None
        and item.status is FileStatus.PRESENT
        and (item.lrc_valid is False)
        and (item.lrc_accepted_at is not None)
    )


async def comparison(session: AsyncSession, item: File) -> dict[str, Any]:
    archivo = await _archivo_de(session, item)
    detail = await asyncio.to_thread(_leer, archivo)
    if detail is None:
        raise CompareError("There is no readable .lrc next to this file.")
    document = detail.document
    settings = get_app_settings()
    recibe = can_search_again(item)
    validation = validate_lrc(
        document,
        duration_s=item.duration_s,
        title=item.tag_title,
        artist=item.tag_artist,
        encoding_ok=detail.encoding_ok,
        line_endings_ok=detail.line_endings_ok,
    )
    link = await session.scalar(select(FileLyrics).where(FileLyrics.file_id == item.id))
    lyric = (
        await session.get(Lyrics, link.lyrics_id)
        if link
        else await _letra_por_identidad(session, item)
    )
    de_lydarr = None
    if lyric is not None and lyric.synced_content:
        de_lydarr = parse_lrc(lyric.synced_content)
    elif lyric is not None and lyric.plain_content:
        de_lydarr = parse_plain(lyric.plain_content)
    tolerancia = settings.lrc_duration_tolerance_s
    ultima = document.last_timestamp_s
    estado_disco, _s, _p = lrc_ajeno.imported_lyric(
        document, "\n".join((linea.text for linea in document.lines))
    )
    bajada = _bajada(lyric, estado_disco)
    return {
        "file": {"id": item.id, "path": item.path},
        "lyric_file": str(archivo),
        "reasons": list(validation.issues),
        "noted": list(validation.noted),
        "timing_only": bool(validation.issues)
        and set(validation.issues) <= TIMING_ISSUES,
        "tags": {
            "artist": item.tag_artist,
            "title": item.tag_title,
            "album": item.tag_album,
            "duration": item.duration_s,
        },
        "lrc": {
            "artist": document.tags.get("ar"),
            "title": document.tags.get("ti"),
            "album": document.tags.get("al"),
            "duration": ultima,
            "lines": len(document.lines),
            "synced": document.is_synced,
        },
        "lydarr": None
        if de_lydarr is None or lyric is None
        else {
            "artist": lyric.artist,
            "title": lyric.title,
            "album": lyric.album,
            "duration": lyric.duration_s,
            "lines": len(de_lydarr.lines),
            "synced": de_lydarr.is_synced,
            "source": lyric.source.value if lyric.source else None,
            "shared_with": await _hermanos(session, lyric.id, item.id),
        },
        "mismatch": {
            "artist": _discrepa(
                item.tag_artist, document.tags.get("ar"), artist_matches
            ),
            "title": _discrepa(item.tag_title, document.tags.get("ti"), title_matches),
            "duration": bool(
                item.duration_s and ultima and (ultima > item.duration_s + tolerancia)
            ),
        },
        "lrc_lines": _lineas(document, item.duration_s, tolerancia),
        "lydarr_lines": _lineas(de_lydarr, None, tolerancia) if de_lydarr else [],
        "accepted": item.lrc_accepted_at is not None,
        "downgrade": None
        if bajada is None or lyric is None
        else {
            "from": bajada[0],
            "to": bajada[1],
            "shared_with": await _hermanos(session, lyric.id, item.id),
            "version_doubt": lyric.version_doubt.value if lyric.version_doubt else None,
            "gap_s": link.duration_gap_s if link else None,
        },
        "decisions": [
            "keep_file",
            *(["use_lydarr"] if de_lydarr is not None and recibe else []),
            *(["discard_and_search"] if recibe else []),
        ],
    }


async def _archivo_de(session: AsyncSession, item: File) -> Path:
    escrita = await session.scalar(
        select(FileLyrics.lrc_path).where(FileLyrics.file_id == item.id)
    )
    ruta = lyric_file_for(item.path, escrita)
    if escrita is None and await asyncio.to_thread(lrc_present, ruta) is False:
        txt = txt_path_for(item.path)
        if await asyncio.to_thread(lrc_present, txt):
            return txt
    return ruta


def _leer(ruta: Path):
    if readable_lrc(ruta) is None:
        return None
    try:
        destino = validate_within_root(ruta)
    except PathValidationError:
        return None
    return read_lrc_detail(destino)


def _discrepa(del_audio: str | None, del_lrc: str | None, coincide) -> bool:
    if not del_audio or not del_lrc:
        return False
    return not coincide(del_audio, del_lrc)


def _lineas(
    document: LrcDocument, duracion: float | None, tolerancia: float
) -> list[dict[str, Any]]:
    lineas: list[dict[str, Any]] = []
    mayor: float | None = None
    for linea in document.lines:
        problema = None
        t = linea.timestamp_s
        if t is not None and linea.text.strip():
            if mayor is not None and t < mayor:
                problema = "out_of_order"
            elif duracion and t > duracion + tolerancia:
                problema = "past_the_end"
            mayor = t if mayor is None else max(mayor, t)
        lineas.append({"t": t, "text": linea.text, "problem": problema})
    return lineas


async def _hermanos(session: AsyncSession, lyrics_id: int, file_id: int) -> int:
    return (
        await session.scalar(
            select(func.count())
            .select_from(FileLyrics)
            .join(File, File.id == FileLyrics.file_id)
            .where(
                FileLyrics.lyrics_id == lyrics_id,
                FileLyrics.file_id != file_id,
                File.status == FileStatus.PRESENT,
            )
        )
        or 0
    )


async def keep_file(
    session: AsyncSession, item: File, *, confirm_downgrade: bool = False
) -> dict[str, Any]:
    ruta = await _archivo_de(session, item)
    leido = await asyncio.to_thread(lrc_ajeno.read_foreign, ruta)
    if leido is None:
        raise CompareError("There is no readable .lrc next to this file.")
    huella, cuerpo, document, crudo = leido
    estado, sincronizada, plana = lrc_ajeno.imported_lyric(document, cuerpo)
    link = await session.scalar(select(FileLyrics).where(FileLyrics.file_id == item.id))
    lyric = await session.get(Lyrics, link.lyrics_id) if link else None
    creada = False
    if lyric is None:
        lyric, creada = await _letra_de_la_cancion(session, item, status=estado)
    if lyric is None:
        raise CompareError(
            "This file has no artist or duration to file a lyric under. Fix its tags first."
        )
    bajada = _bajada(lyric, estado)
    if bajada is not None and (not confirm_downgrade):
        raise DowngradeNotConfirmed(
            f"This replaces a {bajada[0]} lyric with {('a plain one' if bajada[1] == 'plain' else 'no lyric')}. Confirm it to go ahead."
        )
    antes: dict[str, Any] | None = (
        None
        if creada
        else {
            "status": lyric.status.value,
            "source": lyric.source.value if lyric.source else None,
        }
    )
    copia = None
    anterior = lyric.synced_content or lyric.plain_content
    if (
        lyric.source in HUMAN_SOURCES
        and anterior
        and (strip_lrc_header(anterior).strip() != cuerpo.strip())
    ):
        if lyric.synced_content:
            texto = build_lrc(
                anterior,
                artist=lyric.artist,
                title=lyric.title,
                album=lyric.album,
                duration_s=lyric.duration_s,
            )
            nombre = lrc_path_for(item.path)
        else:
            texto, nombre = (anterior, txt_path_for(item.path))
        try:
            copia = await asyncio.to_thread(discard_text, texto, nombre)
        except RecycleError as error:
            raise CompareError(
                "Your hand-edited lyric could not be copied to the recycle bin, so nothing was changed. The logs say why."
            ) from error
        if antes is not None and copia is not None:
            antes["copy"] = str(copia)
    lyric.status, lyric.synced_content, lyric.plain_content = (
        estado,
        sincronizada,
        plana,
    )
    lyric.source = (
        LyricsSource.MANUAL_EXTERNAL
        if document.is_synced or bajada is not None
        else LyricsSource.IMPORT
    )
    if bajada is not None and lyric.lrclib_id is not None:
        lyric.rejected_lrclib_ids = sorted(
            rejected_ids(lyric.rejected_lrclib_ids) | {lyric.lrclib_id}
        )
    lyric.version_doubt = None
    lyric.checked_at = utcnow()
    if link is None:
        link = FileLyrics(file_id=item.id, lyrics_id=lyric.id)
        session.add(link)
    link.lyrics_id = lyric.id
    link.lrc_path = str(ruta)
    link.lrc_path_lower = path_key(ruta)
    link.content_hash = huella
    link.lrc_tool = document.tags.get("re")
    link.lrc_tool_version = document.tags.get("ve")
    link.lrc_tags = dict(document.tags) or None
    link.written_at = utcnow()
    link.pending_write = False
    item.has_lrc = True
    item.lrc_synced = document.is_synced
    item.lrc_accepted_at = utcnow()
    item.lrc_accepted_fingerprint = acceptance_fingerprint(crudo)
    item.capture_rejected = None
    hermanos = await _hermanos(session, lyric.id, item.id)
    await record_action(
        session,
        ActionType.REVIEW_RESOLVED,
        entity_type=EntityType.FILE,
        entity_id=item.id,
        detail={
            "decision": "lrc_kept",
            "path": item.path,
            "synced": document.is_synced,
            "before": antes,
            "shared_with": hermanos,
            "downgrade": None
            if bajada is None
            else {"from": bajada[0], "to": bajada[1]},
        },
    )
    log.info(
        "Kept the .lrc next to %s as the lyric of its song%s",
        item.path,
        f", which {hermanos} other file(s) share" if hermanos else "",
    )
    return {
        "decision": "keep_file",
        "synced": document.is_synced,
        "shared_with": hermanos,
    }


def _identidad(item: File) -> tuple[str, str, int] | None:
    if not item.tag_artist or not item.duration_s:
        return None
    return (
        normalize_text(item.tag_artist),
        normalize_title(item.tag_title or Path(item.path).stem),
        int(round(item.duration_s)),
    )


async def _letra_por_identidad(session: AsyncSession, item: File) -> Lyrics | None:
    identidad = _identidad(item)
    if identidad is None:
        return None
    return await session.scalar(
        select(Lyrics).where(
            Lyrics.artist_norm == identidad[0],
            Lyrics.title_norm == identidad[1],
            Lyrics.duration_s == identidad[2],
        )
    )


async def _letra_de_la_cancion(
    session: AsyncSession, item: File, *, status: LyricsStatus
) -> tuple[Lyrics | None, bool]:
    identidad = _identidad(item)
    if identidad is None:
        return (None, False)
    titulo = item.tag_title or Path(item.path).stem
    lyric = await _letra_por_identidad(session, item)
    if lyric is None:
        lyric = Lyrics(
            artist_norm=identidad[0],
            title_norm=identidad[1],
            duration_s=identidad[2],
            artist=item.tag_artist,
            title=titulo,
            status=status,
        )
        session.add(lyric)
        await session.flush()
        return (lyric, True)
    return (lyric, False)


async def use_lydarr(session: AsyncSession, item: File) -> dict[str, Any]:
    if not can_search_again(item):
        raise CompareError(
            "Lydarr does not write lyrics for this file: it is loose in Lidarr's folders, so nothing was changed."
        )
    link = await session.scalar(select(FileLyrics).where(FileLyrics.file_id == item.id))
    lyric = (
        await session.get(Lyrics, link.lyrics_id)
        if link
        else await _letra_por_identidad(session, item)
    )
    if lyric is None or not (lyric.synced_content or lyric.plain_content):
        raise CompareError("Lydarr has no lyric for this track to write.")
    if link is None:
        link = FileLyrics(file_id=item.id, lyrics_id=lyric.id)
        session.add(link)
    link.pending_write = True
    await session.commit()
    try:
        escrito = await p6_escritura.write_pending(
            file_ids=[item.id], replace_foreign=True
        )
    except TaskBusy as error:
        link.pending_write = False
        await session.commit()
        raise CompareError(
            "Lyric writing is busy right now, so nothing was changed. Try again in a moment."
        ) from error
    except Exception:
        link.pending_write = False
        await session.commit()
        raise
    if not (escrito.written or escrito.unchanged):
        link.pending_write = False
        await session.commit()
        raise CompareError(
            "Lydarr could not write its lyric over this file, so nothing was changed. The logs say why."
        )
    _olvidar_aceptacion(item)
    await record_action(
        session,
        ActionType.REVIEW_RESOLVED,
        entity_type=EntityType.FILE,
        entity_id=item.id,
        detail={
            "decision": "lydarrs_lyric_already_there"
            if escrito.unchanged and (not escrito.written)
            else "lrc_replaced_by_lydarr",
            "path": item.path,
        },
    )
    return {
        "decision": "use_lydarr",
        "written": escrito.written,
        "unchanged": escrito.unchanged,
    }


async def discard_and_search(session: AsyncSession, item: File) -> dict[str, Any]:
    if not can_search_again(item):
        raise CompareError(
            "Lydarr does not search lyrics for this file: it is loose in Lidarr's folders, so nothing was changed."
        )
    ruta = await _archivo_de(session, item)
    deshace_una_aceptacion = await asyncio.to_thread(
        _sigue_siendo_lo_aceptado, item, ruta
    )
    try:
        destino = (await asyncio.to_thread(discard_file, ruta)).to
    except RecycleError as error:
        if error.destination is None:
            log.error("Could not set aside the .lrc of %s: %s", item.path, error)
            raise CompareError(
                "The .lrc could not be removed, so nothing was changed."
            ) from error
        destino = Path(error.destination)
        log.warning("Set aside but not verified: the .lrc of %s (%s)", item.path, error)
    except (OSError, PathValidationError) as error:
        log.error("Could not set aside the .lrc of %s: %s", item.path, error)
        raise CompareError(
            "The .lrc could not be removed, so nothing was changed."
        ) from error
    link = await session.scalar(select(FileLyrics).where(FileLyrics.file_id == item.id))
    if link is not None:
        link.lrc_path = None
        link.lrc_path_lower = None
        link.content_hash = None
    item.has_lrc = False
    item.lrc_synced = None
    item.lrc_valid = None
    item.lrc_issues = None
    _olvidar_aceptacion(item)
    await record_action(
        session,
        ActionType.REVIEW_RESOLVED,
        entity_type=EntityType.FILE,
        entity_id=item.id,
        detail={
            "decision": "lrc_discarded",
            "path": item.path,
            "recycled_to": str(destino) if destino is not None else None,
            **({"deleted": True} if destino is None else {}),
        },
    )
    await session.commit()
    try:
        busqueda = await search_files(
            [item.id], force=True, replace_manual=deshace_una_aceptacion
        )
    except TaskBusy:
        return {"decision": "discard_and_search", "searched": False}
    return {"decision": "discard_and_search", "searched": True, "search": busqueda}


def _sigue_siendo_lo_aceptado(item: File, ruta: Path) -> bool:
    if item.lrc_accepted_at is None or item.lrc_accepted_fingerprint is None:
        return False
    detail = _leer(ruta)
    return (
        detail is not None
        and acceptance_fingerprint(detail.raw) == item.lrc_accepted_fingerprint
    )


def _olvidar_aceptacion(item: File) -> None:
    item.lrc_accepted_at = None
    item.lrc_accepted_fingerprint = None
    item.capture_rejected = None


ACTIONS = {
    "keep_file": keep_file,
    "use_lydarr": use_lydarr,
    "discard_and_search": discard_and_search,
}
