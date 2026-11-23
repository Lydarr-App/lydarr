from __future__ import annotations
import asyncio
import os
import re
import shutil
import sqlite3
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from sqlalchemy import Integer, cast, delete, func, select
from app.clients.lidarr import CIRCUIT_NAME as LIDARR_CIRCUIT
from app.clients.lidarr import LidarrAuthError, LidarrClient, LidarrError
from app.clients.lrclib import LrclibClient
from app.core.circuito import get_circuit
from app.core.config import get_settings
from app.core.privado import nuevo_privado
from app.core.registro import get_logger, human_duration, human_size, local_now, named
from app.core.settings_store import (
    get_app_settings,
    is_configured,
    scans_to_confirm_absence,
)
from app.db.base import utcnow
from app.db.enums import (
    HUMAN_SOURCES,
    NEEDS_REVIEW_STATUSES,
    NO_LYDARR_LYRIC,
    ActionType,
    CatalogStatus,
    EntityType,
    FileStatus,
    LyricsSource,
    LyricsStatus,
    MessageLevel,
    RunStatus,
    coverage_bucket,
    expects_lrc_file,
)
from app.db.migraciones import quick_check
from app.db.models import (
    ActionLog,
    Album,
    Artist,
    CoverageSnapshot,
    DiscardedFile,
    File,
    FileLyrics,
    History,
    Lyrics,
    Message,
    Task,
    Track,
)
from app.db.session import session_scope
from app.processes import p2_escaneo as p2
from app.processes import p3_reconciliacion as p3
from app.processes import p4_letras
from app.processes import p6_escritura as p6
from app.services import descartes, lrc_ajeno, mundos, nivel_elevado, presencia
from app.services.actualizacion import (
    check_for_update,
    last_failure,
    seconds_until_next_check,
)
from app.services.audio import AudioReadError, Quality, classify_quality, probe_audio
from app.services.catalogo import album_in_catalog, artist_in_catalog
from app.services.historial import record_action
from app.services.imagenes_cache import cache_dir
from app.services.lrc import (
    ISSUE_LINE_ENDINGS,
    ISSUE_UNREADABLE,
    LrcDocument,
    acceptance_fingerprint,
    keep_acceptance_current,
    lrc_path_for,
    lrc_present,
    lyric_file_for,
    lyric_paths_for,
    read_lrc_detail,
    strip_lrc_header,
    txt_path_for,
    validate_lrc,
)
from app.services.mensajes import clear_message, raise_message
from app.services.normalizacion import normalize_text, normalize_title
from app.services.otra_version import version_doubt
from app.services.reciclaje import Discarded, RecycleError, discard_file
from app.services.rutas import downed_roots, is_own_root, local_roots, path_key, root_of
from app.services.tareas import (
    TaskBusy,
    TaskOutcome,
    report_progress,
    request_coverage_snapshot,
    runs_on_its_own,
    task_cadence,
    task_run,
)

log = get_logger("Maintenance")
TASK_RETRY_LYRICS = "retry_lyrics"
TASK_ORPHAN_LYRICS = "orphan_lyrics"
TASK_CLEAN_RECYCLE = "clean_recycle"
TASK_CLEAN_ARTWORK = "clean_artwork"
TASK_VALIDATE_LRC = "validate_lrc"
TASK_DECATALOGED = "handle_decataloged"
TASK_BACKUP = "backup_database"
TASK_STATE_RECONCILE = "reconcile_state"
TASK_COVERAGE = "capture_coverage"
TASK_PURGE = "purge_old_records"
TASK_CLEANUP = "cleanup"
TASK_UPDATE_CHECK = "check_for_update"
TASK_REFRESH_METADATA = "refresh_metadata"
TASK_LIDARR_HEALTH = "check_lidarr"
TASK_LOG_LEVEL = "enforce_log_level"
MESSAGE_UPDATE_AVAILABLE = "update_available"
MESSAGE_BACKUP_DATABASE_DAMAGED = "backup_database_damaged"
MESSAGE_ABSENCE_PENDING = "absence_pending"
MESSAGE_DISCARDED_OLD = "discarded_files_old"
MESSAGE_LYRICS_NEVER_LOOKED_UP = "lyrics_never_looked_up"
_LOOKUP_GRACE_RUNS = 2
SUBTASKS: dict[str, tuple[str, str]] = {
    TASK_VALIDATE_LRC: (TASK_STATE_RECONCILE, "validate_lrc_every_days"),
    TASK_ORPHAN_LYRICS: (TASK_STATE_RECONCILE, "orphan_lyrics_every_days"),
    TASK_CLEAN_RECYCLE: (TASK_CLEANUP, "clean_recycle_every_days"),
    TASK_CLEAN_ARTWORK: (TASK_CLEANUP, "clean_artwork_every_days"),
    TASK_PURGE: (TASK_CLEANUP, "purge_history_every_days"),
}
_CADENCIA = {nombre: ajuste for nombre, (_madre, ajuste) in SUBTASKS.items()}
_HOLGURA_CADENCIA = timedelta(minutes=10)


async def _le_toca(name: str) -> bool:
    if name in get_app_settings().disabled_tasks:
        return False
    dias = getattr(get_app_settings(), _CADENCIA[name])
    if dias <= 1:
        return True
    async with session_scope() as session:
        fila = await session.scalar(select(Task).where(Task.name == name))
    if fila is None or fila.last_run_at is None:
        return True
    return fila.last_run_at <= utcnow() - timedelta(days=dias) + _HOLGURA_CADENCIA


def _absorb(
    result: MaintenanceResult,
    counts: dict[str, int],
    outcome: TaskOutcome,
    *,
    mapa: dict[str, str],
) -> None:
    for origen, destino in mapa.items():
        if result.counts:
            counts[destino] = result.counts.get(origen, 0)
    if result.is_complete:
        return
    outcome.status = result.status
    if result.message and (not outcome.message):
        outcome.message = result.message


@dataclass
class MaintenanceResult:
    task: str
    status: RunStatus = RunStatus.COMPLETE
    counts: dict[str, int] | None = None
    message: str | None = None

    @property
    def is_complete(self) -> bool:
        return self.status is RunStatus.COMPLETE


_ESCALA: tuple[RunStatus, ...] = (
    RunStatus.COMPLETE,
    RunStatus.INCOMPLETE,
    RunStatus.ABORTED,
    RunStatus.FAILED,
)


def _weakest(*estados: RunStatus) -> RunStatus:
    return max(
        estados, key=lambda uno: _ESCALA.index(uno) if uno in _ESCALA else len(_ESCALA)
    )


async def retry_lyrics(client: LrclibClient | None = None) -> MaintenanceResult:
    async with task_run(
        [TASK_RETRY_LYRICS, p4_letras.TASK_NAME, p6.TASK_NAME]
    ) as outcome:
        result = await p4_letras.resolve_lyrics(client=client)
        if runs_on_its_own(p6.TASK_NAME):
            written = await p6.write_pending()
        else:
            log.info(
                "Lyrics found are left pending: %s is switched off, so nothing was written",
                p6.TASK_NAME,
            )
            written = p6.WriteResult(status=RunStatus.COMPLETE)
        counts = {
            "queries": result.queries,
            "synced": result.synced,
            "plain": result.plain,
            "upgraded": result.upgraded,
            "offered": result.offered,
            "not_found": result.not_found,
            "written": written.written,
        }
        outcome.detail = dict(counts)
        outcome.status = _weakest(result.status, written.status)
        outcome.message = (
            " · ".join((texto for texto in (result.message, written.message) if texto))
            or None
        )
    if result.linked:
        request_coverage_snapshot(f"{result.linked} lyric(s) resolved")
    p6.request_turns_after_writing(written)
    return MaintenanceResult(
        task=TASK_RETRY_LYRICS,
        status=outcome.status,
        counts=counts,
        message=outcome.message,
    )


async def clean_recycle() -> MaintenanceResult:
    async with task_run(TASK_CLEAN_RECYCLE) as outcome:
        settings = get_app_settings()
        corte = utcnow() - timedelta(days=settings.recycle_retention_days)
        async with session_scope() as session:
            vencidos = list(
                await session.scalars(
                    select(DiscardedFile.id)
                    .where(DiscardedFile.discarded_at < corte)
                    .order_by(DiscardedFile.discarded_at)
                )
            )
        borrados = 0
        fallidos = 0
        for entry_id in vencidos:
            try:
                async with session_scope() as session:
                    await descartes.delete_forever(session, entry_id)
                borrados += 1
            except Exception as error:
                log.warning("Could not clean up discarded file %d: %s", entry_id, error)
                fallidos += 1
        result = MaintenanceResult(
            task=TASK_CLEAN_RECYCLE,
            status=RunStatus.INCOMPLETE if fallidos else RunStatus.COMPLETE,
            counts={"deleted": borrados, "failed": fallidos},
        )
        if fallidos:
            result.message = (
                f"{fallidos} files in the recycle bin could not be deleted. See Logs."
            )
        log.info(
            "Recycle bin cleanup: %d deleted, %d failed, older than %d days",
            borrados,
            fallidos,
            settings.recycle_retention_days,
        )
        outcome.report(result.status, result.message, **result.counts or {})
    return result


async def recycle_orphan_lyrics() -> MaintenanceResult:
    counts = {"recycled": 0, "deleted": 0, "failed": 0, "waiting": 0}
    umbral = scans_to_confirm_absence()
    async with task_run(TASK_ORPHAN_LYRICS) as outcome:
        async with session_scope() as session:
            rows = await session.execute(
                select(
                    FileLyrics.id, FileLyrics.lrc_path, File.missing_scans, File.path
                )
                .join(File, FileLyrics.file_id == File.id)
                .where(
                    File.status == FileStatus.MISSING,
                    File.replaced_by_id.is_(None),
                    FileLyrics.lrc_path.is_not(None),
                )
            )
            en_uso = {
                str(letra).lower()
                for (ruta,) in await session.execute(
                    select(File.path).where(File.status == FileStatus.PRESENT)
                )
                for letra in lyric_paths_for(ruta)
            }
            candidatos = [
                (link_id, path, scans, audio)
                for link_id, path, scans, audio in rows
                if path and str(path).lower() not in en_uso
            ]
        orphans = [
            (link_id, path)
            for link_id, path, scans, _ in candidatos
            if (scans or 0) >= umbral
        ]
        esperando = [
            audio for _, _, scans, audio in candidatos if (scans or 0) < umbral
        ]
        counts["waiting"] = len(esperando)
        await _report_pending_absences(esperando, umbral)
        for link_id, stored_path in orphans:
            retirado = await asyncio.to_thread(_recycle_quietly, Path(stored_path))
            async with session_scope() as session:
                link = await session.get(FileLyrics, link_id)
                if link is None:
                    continue
                if retirado is None:
                    counts["failed"] += 1
                    continue
                moved = retirado.to
                if moved is None:
                    link.lrc_path = None
                    link.lrc_path_lower = None
                    counts["deleted"] += 1
                    await record_action(
                        session,
                        ActionType.LRC_DELETED,
                        entity_type=EntityType.FILE,
                        entity_id=link.file_id,
                        detail={"reason": "orphan", "path": stored_path},
                    )
                    continue
                if moved != Path(stored_path):
                    await descartes.record(
                        session,
                        origin=stored_path,
                        destination=moved,
                        file_id=link.file_id,
                    )
                link.lrc_path = None
                link.lrc_path_lower = None
                counts["recycled"] += 1
                await record_action(
                    session,
                    ActionType.LRC_RECYCLED,
                    entity_type=EntityType.FILE,
                    entity_id=link.file_id,
                    detail={"reason": "orphan", "moved_to": str(moved)},
                )
        outcome.detail = dict(counts)
    return MaintenanceResult(task=TASK_ORPHAN_LYRICS, counts=counts)


async def _report_old_discards(counts: dict[str, int]) -> None:
    async with session_scope() as session:
        vencidos = await descartes.overdue(session)
        if not vencidos:
            await clear_message(session, MESSAGE_DISCARDED_OLD)
            return
        dias = get_app_settings().discarded_notice_days
        mas_viejo = min((fila.discarded_at for fila in vencidos))
        await raise_message(
            session,
            MESSAGE_DISCARDED_OLD,
            level=MessageLevel.INFO,
            detail={
                "count": len(vencidos),
                "older_than_days": dias,
                "oldest_days": (utcnow() - mas_viejo).days,
                "files": [fila.origin_path for fila in vencidos[:_PENDING_LISTED]],
            },
        )
    counts["discarded_old"] = len(vencidos)
    log.info(
        "%d files have been discarded for more than %d days, the oldest %d days ago",
        len(vencidos),
        dias,
        (utcnow() - mas_viejo).days,
    )


async def _report_pending_absences(esperando: list[str], umbral: int) -> None:
    if not esperando:
        async with session_scope() as session:
            await clear_message(session, MESSAGE_ABSENCE_PENDING)
        return
    raices = local_roots()
    fuera_de_raiz = sum(
        (1 for ruta in esperando if root_of(ruta, roots=raices) is None)
    )
    async with session_scope() as session:
        await raise_message(
            session,
            MESSAGE_ABSENCE_PENDING,
            level=MessageLevel.INFO,
            detail={
                "count": len(esperando),
                "scans_required": umbral,
                "scan_runs_on_its_own": runs_on_its_own(p2.TASK_NAME),
                "out_of_every_root": fuera_de_raiz,
                "files": esperando[:_PENDING_LISTED],
            },
        )
    log.info(
        "%d absences are waiting for confirmation before their .lrc is recycled (%d complete scans required): %s",
        len(esperando),
        umbral,
        named(esperando),
    )


_PENDING_LISTED = 20


def _recycle_quietly(path: Path) -> Discarded | None:
    if presencia.presence(path) is presencia.Presence.ABSENT:
        return Discarded(path)
    try:
        return discard_file(path)
    except RecycleError as error:
        if error.destination is not None:
            log.warning("Set aside but not verified: %s (%s)", path, error)
            return Discarded(Path(error.destination))
        return None


async def clean_artwork_cache() -> MaintenanceResult:
    counts = {"removed": 0, "freed_bytes": 0, "kept": 0}
    async with task_run(TASK_CLEAN_ARTWORK) as outcome:
        async with session_scope() as session:
            artists = set(
                await session.scalars(
                    select(Artist.lidarr_id).where(Artist.lidarr_id.is_not(None))
                )
            )
            albums = set(
                await session.scalars(
                    select(Album.lidarr_id).where(Album.lidarr_id.is_not(None))
                )
            )
        if not artists:
            log.info("Artwork cleanup skipped: the catalogue is empty")
            outcome.detail = {"skipped": "empty catalogue"}
            return MaintenanceResult(task=TASK_CLEAN_ARTWORK, counts=counts)
        cleanup = await asyncio.to_thread(_sweep_artwork, artists, albums)
        counts = dict(cleanup)
        outcome.detail = dict(counts)
        if counts["removed"]:
            log.info(
                "Artwork cleanup removed %d folders, %d bytes freed",
                counts["removed"],
                counts["freed_bytes"],
            )
    return MaintenanceResult(task=TASK_CLEAN_ARTWORK, counts=counts)


def _sweep_artwork(artists: set[int], albums: set[int]) -> dict[str, int]:
    counts = {"removed": 0, "freed_bytes": 0, "kept": 0}
    root = cache_dir()
    if presencia.presence(root) is not presencia.Presence.DIR:
        return counts
    real_root = root.resolve()
    for folder, owners in ((root, artists), (root / "Albums", albums)):
        if presencia.presence(folder) is not presencia.Presence.DIR or not owners:
            continue
        if not folder.resolve().is_relative_to(real_root):
            log.warning(
                "Artwork cleanup skipped %s: it points outside the artwork folder",
                folder,
            )
            continue
        for entry in folder.iterdir():
            if (
                presencia.presence(entry) is not presencia.Presence.DIR
                or entry.name == "Albums"
            ):
                continue
            if entry.is_symlink():
                counts["kept"] += 1
                continue
            if not (entry.name.isascii() and entry.name.isdecimal()):
                counts["kept"] += 1
                continue
            if int(entry.name) in owners:
                counts["kept"] += 1
                continue
            counts["removed"] += 1
            counts["freed_bytes"] += sum(
                (
                    item.stat().st_size
                    for item in entry.rglob("*")
                    if presencia.presence(item) is presencia.Presence.FILE
                )
            )
            shutil.rmtree(entry, ignore_errors=True)
    return counts


async def validate_lrc_files() -> MaintenanceResult:
    counts = {
        "checked": 0,
        "invalid": 0,
        "queued": 0,
        "vanished": 0,
        "skipped_root_down": 0,
        "skipped_unreadable": 0,
    }
    async with task_run(TASK_VALIDATE_LRC) as outcome:
        caidas = await asyncio.to_thread(downed_roots)
        if caidas:
            log.warning(
                "Not validating anything under %s: the root is not available, so a missing .lrc there means the disk is gone, not the file",
                ", ".join(sorted(caidas)),
            )
        async with session_scope() as session:
            rows = list(
                await session.execute(
                    select(
                        File.id,
                        File.path,
                        File.duration_s,
                        File.tag_title,
                        File.tag_artist,
                        FileLyrics.lrc_path,
                    )
                    .outerjoin(FileLyrics, FileLyrics.file_id == File.id)
                    .where(File.has_lrc.is_(True), File.status == FileStatus.PRESENT)
                )
            )
        desaparecidos: list[int] = []
        for file_id, audio_path, duration_s, title, artist, escrita in rows:
            if root_of(audio_path) in caidas:
                counts["skipped_root_down"] += 1
                continue
            counts["checked"] += 1
            outcome_check = await asyncio.to_thread(
                _check_lrc,
                lyric_file_for(audio_path, escrita),
                duration_s,
                title,
                artist,
            )
            async with session_scope() as session:
                row = await session.get(File, file_id)
                if row is None:
                    continue
                if outcome_check is None:
                    desaparecidos.append(file_id)
                    continue
                if outcome_check == SIN_SABER:
                    counts["skipped_unreadable"] += 1
                    continue
                valid, issues, huella = outcome_check
                row.lrc_valid = valid
                row.lrc_issues = list(issues) or None
                keep_acceptance_current(row, huella)
                if not valid:
                    counts["invalid"] += 1
                    link = await session.scalar(
                        select(FileLyrics)
                        .join(Lyrics, FileLyrics.lyrics_id == Lyrics.id)
                        .where(
                            FileLyrics.file_id == file_id,
                            Lyrics.source.not_in(HUMAN_SOURCES),
                        )
                    )
                    if (
                        link is not None
                        and (not link.pending_write)
                        and (row.lrc_accepted_at is None)
                    ):
                        link.pending_write = True
                        counts["queued"] += 1
                        log.info(
                            "The .lrc of %s does not check out (%s); queued for rewriting from what the database holds",
                            audio_path,
                            ", ".join(issues),
                        )
                elif ISSUE_LINE_ENDINGS in issues:
                    link = await session.scalar(
                        select(FileLyrics).where(FileLyrics.file_id == file_id)
                    )
                    if link is not None and (not link.pending_write):
                        link.pending_write = True
                        counts["queued"] += 1
                        log.info(
                            "The .lrc of %s is not in our line endings; queued for rewriting with the same content",
                            audio_path,
                        )
        counts["vanished"] += await p3.requeue_missing_on_disk(desaparecidos)
        outcome.detail = dict(counts)
    return MaintenanceResult(task=TASK_VALIDATE_LRC, counts=counts)


SIN_SABER = "unknown"


def _check_lrc(
    target: Path, duration_s: float | None, title: str | None, artist: str | None
) -> tuple[bool, tuple[str, ...], str | None] | str | None:
    detail = read_lrc_detail(target)
    if detail is None:
        presente = lrc_present(target)
        if presente is None:
            return SIN_SABER
        if presente:
            return (False, (ISSUE_UNREADABLE,), None)
        return None
    validation = validate_lrc(
        detail.document,
        duration_s=duration_s,
        title=title,
        artist=artist,
        encoding_ok=detail.encoding_ok,
        line_endings_ok=detail.line_endings_ok,
    )
    return (validation.valid, validation.issues, acceptance_fingerprint(detail.raw))


async def handle_decataloged() -> MaintenanceResult:
    counts = {"uncataloged": 0, "archived": 0}
    async with task_run(TASK_DECATALOGED) as outcome:
        async with session_scope() as session:
            gone = list(
                await session.scalars(select(Track).where(Track.in_catalog.is_(False)))
            )
            track_ids = [track.id for track in gone]
            if track_ids:
                affected = list(
                    await session.scalars(
                        select(File).where(File.track_id.in_(track_ids))
                    )
                )
                for item in affected:
                    hay = await asyncio.to_thread(presencia.presence, item.path)
                    if hay is not presencia.Presence.ABSENT:
                        item.track_id = None
                        item.catalog_status = CatalogStatus.UNCATALOGED
                        counts["uncataloged"] += 1
                        continue
                    session.add(
                        History(
                            entity_type=EntityType.FILE,
                            entity_id=item.id,
                            snapshot={
                                "path": item.path,
                                "audio_hash": item.audio_hash,
                                "duration_s": item.duration_s,
                            },
                            reason="decataloged_and_missing",
                        )
                    )
                    item.status = FileStatus.MISSING
                    item.missing_scans = 0
                    item.track_id = None
                    item.catalog_status = CatalogStatus.UNCATALOGED
                    counts["archived"] += 1
        outcome.detail = dict(counts)
    return MaintenanceResult(task=TASK_DECATALOGED, counts=counts)


class BackupRefused(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


async def backup_database() -> MaintenanceResult:
    counts = {"removed_old": 0}
    destination: Path | None = None
    estado = RunStatus.COMPLETE
    async with task_run(TASK_BACKUP, action=ActionType.BACKUP_CREATED) as outcome:
        try:
            destination, removed = await asyncio.to_thread(_run_backup)
        except BackupRefused as error:
            async with session_scope() as session:
                await raise_message(
                    session,
                    MESSAGE_BACKUP_DATABASE_DAMAGED,
                    level=MessageLevel.ERROR,
                    detail={
                        "detail": "The database failed its integrity check, so no backup was made and the existing ones were kept. Restore the most recent good backup.",
                        "problems": error.problems,
                    },
                )
            estado = RunStatus.FAILED
            outcome.report(
                estado, "The database failed its integrity check; no backup was made."
            )
            return MaintenanceResult(task=TASK_BACKUP, status=estado, counts=counts)
        async with session_scope() as session:
            await clear_message(session, MESSAGE_BACKUP_DATABASE_DAMAGED)
        counts["removed_old"] = removed
        outcome.detail = {"backup": str(destination), **counts}
        outcome.report(estado, f"Saved {destination.name}")
    return MaintenanceResult(
        task=TASK_BACKUP,
        status=estado,
        counts=counts,
        message=str(destination) if destination else None,
    )


_FECHA_DE_RESPALDO = re.compile("^lydarr_.*?(\\d{8}_\\d{6})\\.(?:db|zip)$")


def _run_backup() -> tuple[Path, int]:
    from app import __version__
    from app.core.config_xml import FILE_NAME as CONFIG_XML

    settings = get_settings()
    app_settings = get_app_settings()
    problemas = quick_check(settings.database_path)
    if problemas:
        log.error(
            "The database failed its integrity check, so it was not backed up: %s",
            "; ".join(problemas),
        )
        raise BackupRefused(problemas)
    folder = settings.backups_path
    folder.mkdir(parents=True, exist_ok=True)
    stamp = local_now().strftime("%Y%m%d_%H%M%S")
    destination = folder / f"lydarr_backup_v{__version__}_{stamp}.zip"
    copia = folder / f".lydarr_{stamp}.db.tmp"
    temporal = folder / f".{destination.name}.tmp"
    try:
        nuevo_privado(copia)
        nuevo_privado(temporal)
        source = sqlite3.connect(settings.database_path)
        try:
            target = sqlite3.connect(copia)
            try:
                source.backup(target)
            finally:
                target.close()
        finally:
            source.close()
        config_xml = settings.config_dir / CONFIG_XML
        with zipfile.ZipFile(temporal, "w", zipfile.ZIP_DEFLATED) as archivo:
            archivo.write(copia, "lydarr.db")
            if presencia.is_file(config_xml):
                archivo.write(config_xml, CONFIG_XML)
        with temporal.open("rb") as escrito:
            os.fsync(escrito.fileno())
        os.replace(temporal, destination)
    finally:
        copia.unlink(missing_ok=True)
        temporal.unlink(missing_ok=True)
    cutoff = local_now() - timedelta(days=app_settings.backup_retention_days)
    removed = 0
    for old in folder.glob("lydarr_*"):
        encontrada = _FECHA_DE_RESPALDO.match(old.name)
        if old == destination or encontrada is None:
            continue
        when = _parse_stamp(encontrada.group(1))
        if when is not None and when < cutoff:
            old.unlink(missing_ok=True)
            removed += 1
    log.info(
        "Backup -> %s (%s), %d day retention, %d old copies removed",
        destination,
        human_size(destination.stat().st_size),
        app_settings.backup_retention_days,
        removed,
    )
    return (destination, removed)


def _parse_stamp(text: str):
    try:
        return datetime.strptime(text, "%Y%m%d_%H%M%S")
    except ValueError:
        return None


async def reconcile_state() -> MaintenanceResult:
    counts = {
        "queued_rewrite": 0,
        "adopted": 0,
        "imported": 0,
        "recovered": 0,
        "recovered_in_doubt": 0,
        "captured": 0,
        "rejected": 0,
        "foreign_txt": 0,
        "discarded_old": 0,
        "validated": 0,
        "invalid": 0,
        "skipped_root_down": 0,
        "skipped_unreadable": 0,
        "orphans_recycled": 0,
        "orphan_failures": 0,
        "stages_skipped": 0,
        "orphans_waiting": 0,
    }
    async with task_run(
        [TASK_STATE_RECONCILE, TASK_VALIDATE_LRC, TASK_ORPHAN_LYRICS]
    ) as outcome:
        await _import_foreign_lrc(counts)
        await _requeue_missing_lrc(counts)
        await _capture_external_edits(counts)
        await _note_foreign_txt(counts)
        await _report_old_discards(counts)
        if await _le_toca(TASK_VALIDATE_LRC):
            _absorb(
                await validate_lrc_files(),
                counts,
                outcome,
                mapa={
                    "checked": "validated",
                    "invalid": "invalid",
                    "skipped_root_down": "skipped_root_down",
                    "skipped_unreadable": "skipped_unreadable",
                },
            )
        else:
            counts["stages_skipped"] += 1
        if await _le_toca(TASK_ORPHAN_LYRICS):
            _absorb(
                await recycle_orphan_lyrics(),
                counts,
                outcome,
                mapa={
                    "recycled": "orphans_recycled",
                    "failed": "orphan_failures",
                    "waiting": "orphans_waiting",
                },
            )
        else:
            counts["stages_skipped"] += 1
        outcome.detail = dict(counts)
    cambiadas = (
        counts["imported"]
        + counts["adopted"]
        + counts["captured"]
        + counts["queued_rewrite"]
    )
    if cambiadas:
        request_coverage_snapshot(f"{cambiadas} lyric file(s) imported or captured")
    return MaintenanceResult(
        task=TASK_STATE_RECONCILE,
        status=outcome.status,
        counts=counts,
        message=outcome.message,
    )


async def _requeue_missing_lrc(counts: dict[str, int]) -> None:
    async with session_scope() as session:
        file_ids = list(
            await session.scalars(
                select(FileLyrics.file_id)
                .join(File, File.id == FileLyrics.file_id)
                .where(
                    FileLyrics.lrc_path.is_not(None),
                    FileLyrics.pending_write.is_(False),
                    File.status == FileStatus.PRESENT,
                )
            )
        )
    counts["queued_rewrite"] += await p3.requeue_missing_on_disk(file_ids)


async def _hand_over_existing_link(
    file_id: int, audio_path: str, counts: dict[str, int]
) -> bool:
    async with session_scope() as session:
        link = await session.scalar(
            select(FileLyrics).where(
                FileLyrics.lrc_path_lower.in_(
                    [path_key(ruta) for ruta in lyric_paths_for(audio_path)]
                )
            )
        )
        if link is None:
            return False
        anterior = await session.get(File, link.file_id)
        if anterior is not None and anterior.status is FileStatus.PRESENT:
            log.debug(
                "The .lrc of %s still belongs to %s, which is present",
                audio_path,
                anterior.path,
            )
            return True
        row = await session.get(File, file_id)
        if row is None:
            return True
        link.file_id = file_id
        link.pending_write = link.pending_write or not row.lrc_valid
        letra = await session.get(Lyrics, link.lyrics_id)
        link.duration_gap_s = (
            p4_letras.reuse_gap(letra, row.duration_s)
            if letra is not None and row.duration_s
            else None
        )
        counts["adopted"] += 1
        log.info("Orphan lyric adopted: %s now owns %s", audio_path, link.lrc_path)
    return True


async def _import_foreign_lrc(counts: dict[str, int]) -> None:
    async with session_scope() as session:
        candidates = list(
            await session.execute(
                select(
                    File.id,
                    File.path,
                    File.duration_s,
                    File.tag_artist,
                    File.tag_title,
                    File.capture_rejected,
                    File.duration_suspect,
                )
                .outerjoin(FileLyrics, FileLyrics.file_id == File.id)
                .where(File.status == FileStatus.PRESENT, FileLyrics.id.is_(None))
            )
        )
    for (
        file_id,
        audio_path,
        duration_s,
        tag_artist,
        tag_title,
        rechazada,
        sospechosa,
    ) in candidates:
        if await _hand_over_existing_link(file_id, audio_path, counts):
            continue
        found = await asyncio.to_thread(
            lrc_ajeno.read_foreign, lrc_path_for(audio_path)
        )
        if found is None or not duration_s or (not tag_artist):
            continue
        fingerprint, body, document, _texto = found
        source, lrclib_id = lrc_ajeno.origin_of(document)
        if source is LyricsSource.MANUAL_EXTERNAL:
            motivos = lrc_ajeno.not_for_this_audio(
                document, duration_s, tag_title, tag_artist
            )
            if motivos:
                log.warning(
                    "Not importing %r: the .lrc on disk does not check out against the audio file (%s)",
                    str(lrc_path_for(audio_path)),
                    ", ".join(motivos),
                )
                counts["rejected"] += 1
                await _set_capture_rejected(file_id, motivos)
                continue
        duda_de_procedencia = (
            lrc_ajeno.doubts_about_yours(
                document,
                duration_s,
                tag_title,
                tag_artist,
                duration_suspect=bool(sospechosa),
            )
            or None
            if source is LyricsSource.MANUAL
            else None
        )
        if (
            duda_de_procedencia
            and rechazada is not None
            and (not lrc_ajeno.only_timing(duda_de_procedencia))
        ):
            counts["rejected"] += 1
            await _set_capture_rejected(file_id, duda_de_procedencia)
            continue
        async with session_scope() as session:
            row = await session.get(File, file_id)
            if row is None:
                continue
            title = row.tag_title or Path(audio_path).stem
            identity = (
                normalize_text(tag_artist),
                normalize_title(title),
                int(round(duration_s)),
            )
            lyric = await session.scalar(
                select(Lyrics).where(
                    Lyrics.artist_norm == identity[0],
                    Lyrics.title_norm == identity[1],
                    Lyrics.duration_s == identity[2],
                )
            )
            if lyric is not None and _difiere(
                body, document, lyric.synced_content, lyric.plain_content
            ):
                row.capture_rejected = [ISSUE_DIFFERS]
                counts["rejected"] += 1
                continue
            if lyric is None:
                estado, sincronizada, plana = lrc_ajeno.imported_lyric(document, body)
                lyric = Lyrics(
                    artist_norm=identity[0],
                    title_norm=identity[1],
                    duration_s=identity[2],
                    artist=tag_artist,
                    title=title,
                    status=estado,
                    source=source,
                    checked_at=utcnow(),
                    synced_content=sincronizada,
                    plain_content=plana,
                    version_doubt=version_doubt(
                        sincronizada,
                        duration_s,
                        None,
                        duration_suspect=row.duration_suspect,
                    )
                    if source in (LyricsSource.IMPORT, LyricsSource.LRCLIB)
                    else None,
                    lrclib_id=lrclib_id,
                    provenance_doubt=duda_de_procedencia,
                )
                session.add(lyric)
                await session.flush()
                if duda_de_procedencia:
                    counts["recovered_in_doubt"] += 1
                    log.warning(
                        "Recovered %r as your own lyric, but it does not check out against the audio file (%s): it waits in Lyrics Review",
                        str(lrc_path_for(audio_path)),
                        ", ".join(duda_de_procedencia),
                    )
            nuevo_vinculo = FileLyrics(
                file_id=file_id,
                lyrics_id=lyric.id,
                lrc_path=str(lrc_path_for(audio_path)),
                lrc_path_lower=path_key(lrc_path_for(audio_path)),
                content_hash=fingerprint,
                lrc_tool=document.tags.get("re"),
                lrc_tool_version=document.tags.get("ve"),
                lrc_tags=dict(document.tags) or None,
                written_at=utcnow(),
                pending_write=False,
            )
            session.add(nuevo_vinculo)
            row.has_lrc = True
            row.lrc_synced = document.is_synced
            row.capture_rejected = None
            counts["imported"] += 1
            if source is not LyricsSource.MANUAL_EXTERNAL:
                counts["recovered"] += 1


async def _capture_external_edits(counts: dict[str, int]) -> None:
    if get_app_settings().external_edit_policy != "protect":
        return
    caidas = await asyncio.to_thread(downed_roots)
    if caidas:
        log.warning(
            "Skipping the search for external edits under %s: the root is not available, so there is nothing there to read",
            ", ".join(sorted(caidas)),
        )
    async with session_scope() as session:
        candidates = list(
            await session.execute(
                select(
                    FileLyrics.id,
                    FileLyrics.lrc_path,
                    FileLyrics.content_hash,
                    File.duration_s,
                    File.tag_title,
                    File.tag_artist,
                    File.id,
                    File.capture_rejected,
                    Lyrics.synced_content,
                    Lyrics.plain_content,
                )
                .join(File, File.id == FileLyrics.file_id)
                .join(Lyrics, Lyrics.id == FileLyrics.lyrics_id)
                .where(
                    File.status == FileStatus.PRESENT,
                    FileLyrics.content_hash.is_not(None),
                    FileLyrics.lrc_path.is_not(None),
                )
            )
        )
    for indice, (
        link_id,
        lrc_path,
        stored,
        duration_s,
        tag_title,
        tag_artist,
        file_id,
        rechazada,
        sincronizada,
        plana,
    ) in enumerate(candidates, start=1):
        report_progress(
            TASK_STATE_RECONCILE,
            phase="Looking for external edits",
            current=indice,
            total=len(candidates),
        )
        raiz = root_of(lrc_path)
        if raiz is None or raiz in caidas:
            continue
        if not duration_s or not tag_artist:
            continue
        found = await asyncio.to_thread(lrc_ajeno.read_foreign, Path(lrc_path))
        if found is None:
            continue
        fingerprint, body, document, _texto = found
        if fingerprint == stored:
            distinto = _difiere(body, document, sincronizada, plana)
            if distinto and rechazada != [ISSUE_DIFFERS]:
                counts["rejected"] += 1
                await _set_capture_rejected(file_id, [ISSUE_DIFFERS])
            elif not distinto and rechazada:
                await _set_capture_rejected(file_id, None)
            continue
        motivos = lrc_ajeno.not_for_this_audio(
            document, duration_s, tag_title, tag_artist
        )
        if motivos:
            log.warning(
                "Not capturing %r: the .lrc on disk does not check out against the audio file (%s)",
                str(lrc_path),
                ", ".join(motivos),
            )
            counts["rejected"] += 1
            await _set_capture_rejected(file_id, motivos)
            continue
        await _capture_one(link_id, body, document, fingerprint, counts)


_CEDER_CADA = 200


def _txt_se_mira(
    ruta: str,
    catalogo: CatalogStatus,
    vinculo: int | None,
    estado: LyricsStatus | None,
    con_letra: bool | None,
    sin_busqueda_propia: bool,
) -> bool:
    if not mundos.in_lookup_scope(ruta, catalogo, manual=True):
        return False
    if vinculo is None:
        return sin_busqueda_propia and is_own_root(ruta)
    if con_letra:
        return True
    return estado in NO_LYDARR_LYRIC


async def _note_foreign_txt(counts: dict[str, int]) -> None:
    caidas = await asyncio.to_thread(downed_roots)
    async with session_scope() as session:
        candidates = list(
            await session.execute(
                select(
                    File.id,
                    File.path,
                    File.foreign_txt_fingerprint,
                    File.catalog_status,
                    FileLyrics.id,
                    FileLyrics.lrc_path,
                    Lyrics.status,
                    Lyrics.synced_content.is_not(None)
                    | Lyrics.plain_content.is_not(None),
                )
                .outerjoin(FileLyrics, FileLyrics.file_id == File.id)
                .outerjoin(Lyrics, Lyrics.id == FileLyrics.lyrics_id)
                .where(File.status == FileStatus.PRESENT)
            )
        )
    sin_busqueda_propia = not get_app_settings().search_own_collection
    raices = local_roots()
    for indice, (
        file_id,
        audio_path,
        antes,
        catalogo,
        vinculo,
        escrita,
        estado,
        con_letra,
    ) in enumerate(candidates):
        if indice % _CEDER_CADA == 0:
            await asyncio.sleep(0)
        raiz = root_of(audio_path, roots=raices)
        if raiz is None or raiz in caidas:
            continue
        txt = txt_path_for(audio_path)
        huella = None
        nombrado = escrita is not None and path_key(escrita) == path_key(txt)
        if (
            _txt_se_mira(
                audio_path, catalogo, vinculo, estado, con_letra, sin_busqueda_propia
            )
            and (not nombrado)
            and (
                await asyncio.to_thread(presencia.presence, txt, follow_symlinks=False)
                not in (presencia.Presence.ABSENT, presencia.Presence.UNKNOWN)
            )
        ):
            leido = await asyncio.to_thread(lrc_ajeno.read_foreign, txt)
            huella = leido[0] if leido is not None else None
        if huella is not None:
            counts["foreign_txt"] += 1
        if huella != antes:
            async with session_scope() as session:
                item = await session.get(File, file_id)
                if item is not None:
                    item.foreign_txt_fingerprint = huella


async def _set_capture_rejected(file_id: int, motivos: list[str] | None) -> None:
    async with session_scope() as session:
        item = await session.get(File, file_id)
        if item is not None:
            item.capture_rejected = motivos


async def _capture_one(
    link_id: int,
    body: str,
    document: LrcDocument,
    fingerprint: str,
    counts: dict[str, int],
) -> None:
    async with session_scope() as session:
        link = await session.get(FileLyrics, link_id)
        if link is None:
            return
        lyric = await session.get(Lyrics, link.lyrics_id)
        item = await session.get(File, link.file_id)
        if lyric is None or item is None:
            return
        hermanos = list(
            await session.execute(
                select(FileLyrics.id, File.path)
                .join(File, File.id == FileLyrics.file_id)
                .where(FileLyrics.lyrics_id == lyric.id, FileLyrics.id != link.id)
            )
        )
        lyric.version_doubt = None
        lyric.provenance_doubt = None
        if document.is_synced:
            lyric.synced_content = body
            lyric.plain_content = None
            lyric.status = LyricsStatus.SYNCED
        else:
            lyric.plain_content = lrc_ajeno.plain_body(body)
            if lyric.status in NEEDS_REVIEW_STATUSES:
                lyric.synced_content = None
            if not lyric.synced_content:
                lyric.status = LyricsStatus.PLAIN
        cambio_el_cuerpo = document.is_synced or not lyric.synced_content
        if lyric.source is not LyricsSource.MANUAL:
            lyric.source = LyricsSource.MANUAL_EXTERNAL
        lyric.checked_at = utcnow()
        link.content_hash = fingerprint
        link.lrc_tool = document.tags.get("re")
        link.lrc_tool_version = document.tags.get("ve")
        link.lrc_tags = dict(document.tags) or None
        item.lrc_synced = document.is_synced
        item.capture_rejected = None
        await record_action(
            session,
            ActionType.LYRICS_CAPTURED,
            entity_type=EntityType.FILE,
            entity_id=link.file_id,
            detail={
                "path": item.path,
                "synced": document.is_synced,
                "replaced_the_body": cambio_el_cuerpo,
                "shared_with": [ruta for _, ruta in hermanos[:_SHARED_LISTED]],
                "shared_total": len(hermanos),
            },
        )
        counts["captured"] += 1
        log.info(
            'Captured an external edit of "%s - %s" from %s%s',
            lyric.artist,
            lyric.title,
            item.path,
            f", which {len(hermanos)} other file(s) share" if hermanos else "",
        )


_SHARED_LISTED = 20
ISSUE_DIFFERS = "differs_from_lydarr"


def _mismo_texto(cuerpo: str, guardado: str) -> bool:

    def versos(texto: str) -> list[str]:
        return [linea.strip() for linea in texto.splitlines() if linea.strip()]

    return versos(strip_lrc_header(cuerpo)) == versos(strip_lrc_header(guardado))


def _difiere(
    cuerpo: str, documento: LrcDocument, sincronizada: str | None, plana: str | None
) -> bool:
    guardada = sincronizada or plana
    if guardada:
        return not _mismo_texto(cuerpo, guardada)
    estado, _s, _p = lrc_ajeno.imported_lyric(documento, cuerpo)
    return estado in (LyricsStatus.SYNCED, LyricsStatus.PLAIN)


async def capture_coverage(when: date | None = None) -> MaintenanceResult:
    today = when or local_now().date()
    counts = {"artists": 0}
    async with task_run(TASK_COVERAGE) as outcome:
        async with session_scope() as session:
            await session.execute(
                delete(CoverageSnapshot).where(CoverageSnapshot.captured_on == today)
            )
            totals = _empty_totals()
            per_artist: dict[int, dict[str, int]] = {}
            rows = await session.execute(
                select(
                    Artist.id,
                    File.id,
                    Lyrics.status,
                    FileLyrics.lrc_path.is_not(None),
                    File.codec,
                    File.bit_depth,
                    FileLyrics.id.is_not(None),
                    File.catalog_status,
                    File.lrc_valid,
                    File.path,
                )
                .select_from(File)
                .outerjoin(Track, File.track_id == Track.id)
                .outerjoin(Album, Track.album_id == Album.id)
                .outerjoin(Artist, Album.artist_id == Artist.id)
                .outerjoin(FileLyrics, FileLyrics.file_id == File.id)
                .outerjoin(Lyrics, FileLyrics.lyrics_id == Lyrics.id)
                .where(File.status == FileStatus.PRESENT)
            )
            for (
                artist_id,
                _file_id,
                status,
                on_disk,
                codec,
                bit_depth,
                buscada,
                catalogo,
                lrc_valido,
                ruta,
            ) in rows:
                bucket = per_artist.setdefault(artist_id, _empty_totals())
                no_valida = lrc_valido is False
                mundo = mundos.world_of(ruta, catalogo)
                pendiente = mundos.is_pending(ruta, catalogo, searched=bool(buscada))
                for target in (totals, bucket):
                    target["files_total"] += 1
                    _add_status(target, status)
                    _add_quality(target, codec, bit_depth)
                    if pendiente:
                        target["lyrics_never_searched"] += 1
                    if mundo is mundos.World.OWN:
                        target["files_own"] += 1
                    elif mundo is mundos.World.LOOSE:
                        target["files_loose"] += 1
                    if expects_lrc_file(status):
                        target["lyrics_expected_on_disk"] += 1
                        if on_disk:
                            target["lyrics_written"] += 1
                            if no_valida:
                                target["lyrics_invalid"] += 1
                    if catalogo == CatalogStatus.UNCATALOGED:
                        target["files_uncataloged"] += 1
            catalog = await session.execute(
                select(
                    Artist.id,
                    func.count(Track.id),
                    func.sum(cast(Track.has_file, Integer)),
                )
                .select_from(Track)
                .join(Album, Track.album_id == Album.id)
                .join(Artist, Album.artist_id == Artist.id)
                .where(Track.in_catalog.is_(True))
                .group_by(Artist.id)
            )
            catalog_totals = {"total": 0, "with_file": 0}
            for artist_id, total, with_file in catalog:
                bucket = per_artist.setdefault(artist_id, _empty_totals())
                bucket["catalog_tracks_total"] = int(total or 0)
                bucket["catalog_tracks_with_file"] = int(with_file or 0)
                catalog_totals["total"] += int(total or 0)
                catalog_totals["with_file"] += int(with_file or 0)
            totals["catalog_tracks_total"] = catalog_totals["total"]
            totals["catalog_tracks_with_file"] = catalog_totals["with_file"]
            totals["artists_total"] = (
                await session.scalar(
                    select(func.count()).select_from(Artist).where(artist_in_catalog())
                )
                or 0
            )
            totals["albums_total"] = (
                await session.scalar(
                    select(func.count()).select_from(Album).where(album_in_catalog())
                )
                or 0
            )
            albumes_por_artista = dict(
                (
                    await session.execute(
                        select(Album.artist_id, func.count())
                        .select_from(Album)
                        .where(album_in_catalog())
                        .group_by(Album.artist_id)
                    )
                ).all()
            )
            session.add(CoverageSnapshot(captured_on=today, artist_id=None, **totals))
            for artist_id, values in per_artist.items():
                if artist_id is None:
                    continue
                values["artists_total"] = 1
                values["albums_total"] = albumes_por_artista.get(artist_id, 0)
                session.add(
                    CoverageSnapshot(captured_on=today, artist_id=artist_id, **values)
                )
                counts["artists"] += 1
        outcome.detail = dict(counts)
        try:
            await _avisar_de_lo_que_nadie_busca()
        except Exception:
            log.exception("Could not check for files never looked up")
            outcome.status = RunStatus.INCOMPLETE
            outcome.message = "The snapshot was saved, but checking for files waiting for a lyrics lookup failed. See the log."
    return MaintenanceResult(
        task=TASK_COVERAGE,
        status=outcome.status,
        counts=counts,
        message=outcome.message,
    )


async def _avisar_de_lo_que_nadie_busca() -> None:
    cadencia = task_cadence(TASK_RETRY_LYRICS)
    if cadencia is None:
        log.warning(
            "Find lyrics has no readable schedule; not checking for files never looked up"
        )
        return
    plazo = cadencia * _LOOKUP_GRACE_RUNS
    esperando = await p4_letras.count_never_looked_up(utcnow() - plazo)
    async with session_scope() as session:
        if not esperando:
            await clear_message(session, MESSAGE_LYRICS_NEVER_LOOKED_UP)
            return
        await raise_message(
            session,
            MESSAGE_LYRICS_NEVER_LOOKED_UP,
            level=MessageLevel.WARNING,
            detail={
                "detail": f"{esperando:,} file(s) have been on disk for more than {_span(plazo)} without a lyrics lookup. Find lyrics is the task that looks them up on its own."
            },
        )


def _span(plazo: timedelta) -> str:
    segundos = int(plazo.total_seconds())
    for nombre, tamano in (("week", 604800), ("day", 86400), ("hour", 3600)):
        if segundos >= tamano and segundos % tamano == 0:
            cuantos = segundos // tamano
            return f"{cuantos} {nombre}{('' if cuantos == 1 else 's')}"
    return f"{max(1, segundos // 60)} minutes"


def _add_quality(
    target: dict[str, int], codec: str | None, bit_depth: int | None
) -> None:
    grupo, alta = classify_quality(codec, bit_depth)
    target[f"files_{grupo.value}"] += 1
    if grupo is Quality.LOSSLESS:
        if alta is None:
            target["files_depth_unknown"] += 1
        elif alta:
            target["files_hi_res"] += 1


def _empty_totals() -> dict[str, int]:
    return {
        "files_total": 0,
        "lyrics_synced": 0,
        "lyrics_plain": 0,
        "lyrics_instrumental": 0,
        "lyrics_missing": 0,
        "lyrics_expected_on_disk": 0,
        "lyrics_written": 0,
        "catalog_tracks_total": 0,
        "catalog_tracks_with_file": 0,
        "files_uncataloged": 0,
        "lyrics_invalid": 0,
        "files_own": 0,
        "files_loose": 0,
        "files_lossless": 0,
        "files_lossy": 0,
        "files_unknown": 0,
        "files_hi_res": 0,
        "files_depth_unknown": 0,
        "lyrics_never_searched": 0,
    }


_SNAPSHOT_COLUMNS = {
    "synced": "lyrics_synced",
    "plain": "lyrics_plain",
    "instrumental": "lyrics_instrumental",
    "none": "lyrics_missing",
}


def _add_status(target: dict[str, int], status: LyricsStatus | None) -> None:
    target[_SNAPSHOT_COLUMNS[coverage_bucket(status)]] += 1


async def cleanup() -> MaintenanceResult:
    counts = {
        "stages_skipped": 0,
        "discarded_deleted": 0,
        "artwork_removed": 0,
        "history": 0,
        "action_log": 0,
        "read_messages": 0,
        "discard_failures": 0,
    }
    async with task_run(
        [TASK_CLEANUP, TASK_CLEAN_RECYCLE, TASK_CLEAN_ARTWORK, TASK_PURGE]
    ) as outcome:
        if await _le_toca(TASK_CLEAN_RECYCLE):
            _absorb(
                await clean_recycle(),
                counts,
                outcome,
                mapa={"deleted": "discarded_deleted", "failed": "discard_failures"},
            )
        else:
            counts["stages_skipped"] += 1
        if await _le_toca(TASK_CLEAN_ARTWORK):
            _absorb(
                await clean_artwork_cache(),
                counts,
                outcome,
                mapa={"removed": "artwork_removed"},
            )
        else:
            counts["stages_skipped"] += 1
        if await _le_toca(TASK_PURGE):
            _absorb(
                await purge_old_records(),
                counts,
                outcome,
                mapa={
                    "history": "history",
                    "action_log": "action_log",
                    "read_messages": "read_messages",
                },
            )
        else:
            counts["stages_skipped"] += 1
        outcome.detail = dict(counts)
    return MaintenanceResult(
        task=TASK_CLEANUP, status=outcome.status, counts=counts, message=outcome.message
    )


async def purge_old_records() -> MaintenanceResult:
    settings = get_app_settings()
    counts = {"history": 0, "action_log": 0, "read_messages": 0}
    async with task_run(TASK_PURGE) as outcome:
        async with session_scope() as session:
            history_cutoff = utcnow() - timedelta(days=settings.history_retention_days)
            result = await session.execute(
                delete(History).where(History.deleted_at < history_cutoff)
            )
            counts["history"] = result.rowcount or 0
            log_cutoff = utcnow() - timedelta(days=settings.action_log_retention_days)
            result = await session.execute(
                delete(ActionLog).where(ActionLog.occurred_at < log_cutoff)
            )
            counts["action_log"] = result.rowcount or 0
            messages_cutoff = utcnow() - timedelta(
                days=settings.read_messages_retention_days
            )
            result = await session.execute(
                delete(Message).where(
                    Message.read_at.is_not(None), Message.read_at < messages_cutoff
                )
            )
            counts["read_messages"] = result.rowcount or 0
        outcome.detail = dict(counts)
    return MaintenanceResult(task=TASK_PURGE, counts=counts)


async def enforce_log_level() -> MaintenanceResult:
    counts = {"restored": 0}
    async with task_run(TASK_LOG_LEVEL) as outcome:
        target = await nivel_elevado.enforce()
        if target is not None:
            counts["restored"] = 1
            log.info("Log level went back to %s: its grace period expired", target)
        outcome.detail = dict(counts)
    return MaintenanceResult(task=TASK_LOG_LEVEL, counts=counts)


__all__ = [
    "TASK_BACKUP",
    "TASK_CLEAN_ARTWORK",
    "TASK_COVERAGE",
    "TASK_DECATALOGED",
    "TASK_ORPHAN_LYRICS",
    "TASK_CLEANUP",
    "TASK_PURGE",
    "TASK_RETRY_LYRICS",
    "TASK_STATE_RECONCILE",
    "TASK_VALIDATE_LRC",
    "MaintenanceResult",
    "TaskBusy",
    "backup_database",
    "check_updates",
    "refresh_metadata",
    "capture_coverage",
    "clean_artwork_cache",
    "cleanup",
    "handle_decataloged",
    "purge_old_records",
    "recycle_orphan_lyrics",
    "reconcile_state",
    "retry_lyrics",
    "validate_lrc_files",
]


async def check_lidarr() -> MaintenanceResult:
    counts = {"reachable": 0}
    async with task_run(TASK_LIDARR_HEALTH) as outcome:
        if not is_configured():
            outcome.detail = {"configured": False}
            return MaintenanceResult(task=TASK_LIDARR_HEALTH, counts=counts)
        settings = get_app_settings()
        rejected = False
        ya_caido = get_circuit(LIDARR_CIRCUIT).known_down
        async with LidarrClient(
            timeout=settings.lidarr_probe_timeout_s, retries=0
        ) as lidarr:
            try:
                await lidarr.get_system_status()
                reachable = True
            except LidarrAuthError:
                reachable = False
                rejected = True
            except LidarrError:
                reachable = False
        counts["reachable"] = int(reachable)
        outcome.detail = dict(counts) | {"key_rejected": rejected}
        if reachable:
            log.debug("Lidarr answered the health probe")
        elif rejected:
            log.warning(
                "Lidarr answered the health probe but rejected the API key. Check it in Settings, Lidarr — the service itself is up"
            )
        elif ya_caido:
            log.debug("Lidarr still did not answer the health probe")
        else:
            log.warning("Lidarr did not answer the health probe")
        await _anotar_caidas_de_lidarr()
    return MaintenanceResult(task=TASK_LIDARR_HEALTH, counts=counts)


async def _anotar_caidas_de_lidarr() -> None:
    circuito = get_circuit(LIDARR_CIRCUIT)
    caido = circuito.known_down
    async with session_scope() as session:
        ultima = await session.scalar(
            select(ActionLog)
            .where(
                ActionLog.action.in_(
                    (ActionType.SERVICE_DOWN, ActionType.SERVICE_RECOVERED)
                )
            )
            .order_by(ActionLog.id.desc())
            .limit(1)
        )
        estaba_caido = ultima is not None and ultima.action is ActionType.SERVICE_DOWN
        if caido and (not estaba_caido):
            await record_action(
                session,
                ActionType.SERVICE_DOWN,
                detail={"service": LIDARR_CIRCUIT, "reason": circuito.last_failure},
            )
            log.info("Lidarr went down; noted in the history")
        elif (
            estaba_caido and circuito.consecutive_failures == 0 and (ultima is not None)
        ):
            duro = utcnow() - ultima.occurred_at
            await record_action(
                session,
                ActionType.SERVICE_RECOVERED,
                detail={
                    "service": LIDARR_CIRCUIT,
                    "down_for_s": max(0, int(duro.total_seconds())),
                },
            )
            log.info(
                "Lidarr is back after %s; noted in the history",
                human_duration(duro.total_seconds()),
            )


async def check_updates() -> MaintenanceResult:
    counts = {"available": 0}
    mensaje: str | None = None
    async with task_run(TASK_UPDATE_CHECK) as outcome:
        espera = seconds_until_next_check()
        release = await check_for_update()
        async with session_scope() as session:
            if release is not None and release.is_newer:
                counts["available"] = 1
                await raise_message(
                    session,
                    MESSAGE_UPDATE_AVAILABLE,
                    level=MessageLevel.INFO,
                    detail={
                        "detail": f"Lydarr {release.version} is available.",
                        "version": release.version,
                        "published": release.published_at,
                        "url": release.url,
                    },
                )
            elif last_failure() is None:
                await clear_message(session, MESSAGE_UPDATE_AVAILABLE)
        fallo = last_failure()
        if espera is not None:
            hora = (local_now() + timedelta(seconds=espera)).strftime("%H:%M")
            if fallo is not None:
                counts["failed"] = 1
                mensaje = f"Could not check for a new version: {fallo.reason}. Ask again after {hora}"
                outcome.report(RunStatus.INCOMPLETE, mensaje)
            else:
                mensaje = f"Checked a few minutes ago; ask again after {hora}"
                outcome.report(RunStatus.COMPLETE, mensaje)
        elif fallo is not None:
            counts["failed"] = 1
            mensaje = f"Could not check for a new version: {fallo.reason}."
            outcome.report(RunStatus.INCOMPLETE, mensaje)
        elif release is not None and release.is_newer:
            mensaje = f"Lydarr {release.version} is available"
            outcome.report(RunStatus.COMPLETE, mensaje)
        elif release is not None:
            from app import __version__

            mensaje = f"Up to date: this is {__version__}"
            outcome.report(RunStatus.COMPLETE, mensaje)
        outcome.detail = dict(counts)
    return MaintenanceResult(
        task=TASK_UPDATE_CHECK, status=outcome.status, counts=counts, message=mensaje
    )


async def refresh_metadata(*, only_incomplete: bool = True) -> MaintenanceResult:
    counts = {"checked": 0, "updated": 0, "failed": 0}
    async with task_run(TASK_REFRESH_METADATA) as outcome:
        async with session_scope() as session:
            query = select(File.id, File.path).where(File.status == FileStatus.PRESENT)
            if only_incomplete:
                query = query.where(File.bit_depth.is_(None))
            pending = list(await session.execute(query))
        settings = get_app_settings()
        limiter = asyncio.Semaphore(max(1, settings.scan_workers))
        batch = max(1, settings.scan_commit_batch_size)
        for start in range(0, len(pending), batch):
            chunk = pending[start : start + batch]
            probes = await asyncio.gather(
                *(_probe_one(path, limiter) for _, path in chunk)
            )
            await _apply_probes(chunk, probes, counts)
            report_progress(
                TASK_REFRESH_METADATA,
                phase="Reading file headers",
                current=min(start + batch, len(pending)),
                total=len(pending),
            )
        outcome.detail = dict(counts)
    return MaintenanceResult(task=TASK_REFRESH_METADATA, counts=counts)


async def _probe_one(path: str, limiter: asyncio.Semaphore):
    async with limiter:
        try:
            return await asyncio.to_thread(probe_audio, path)
        except AudioReadError as error:
            log.debug("Could not read the header of %s: %s", path, error)
            return None


async def _apply_probes(chunk, probes, counts: dict[str, int]) -> None:
    async with session_scope() as session:
        for (file_id, _path), probe in zip(chunk, probes, strict=True):
            counts["checked"] += 1
            if probe is None:
                counts["failed"] += 1
                continue
            row = await session.get(File, file_id)
            if row is None:
                continue
            row.codec = probe.codec
            row.bitrate = probe.bitrate
            row.sample_rate = probe.sample_rate
            row.channels = probe.channels
            row.bit_depth = probe.bit_depth
            row.reported_duration_s = probe.reported_duration_s
            counts["updated"] += 1
