from __future__ import annotations
import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any
from sqlalchemy import and_, inspect, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from app.core.registro import get_logger, named
from app.core.settings_store import get_app_settings
from app.db.base import in_values, utcnow
from app.db.enums import (
    INSTRUMENTAL_STATUSES,
    ON_DISK,
    ActionType,
    CatalogStatus,
    DiscardReason,
    EntityType,
    FileStatus,
    MessageLevel,
    RunStatus,
    TrackStatus,
    coverage_bucket,
)
from app.db.models import Album, Artist, File, FileLyrics, Lyrics, Task, Track
from app.db.session import session_scope
from app.processes import p1_sincronizacion, p2_escaneo, p4_letras, p6_escritura
from app.services import descartes
from app.services.cambios_calidad import record_replaced
from app.services.duplicados import Copy, classify
from app.services.historial import record_action
from app.services.lrc import (
    is_plain_file,
    lrc_on_disk,
    lrc_path_for,
    lyric_destination,
    txt_path_for,
)
from app.services.mensajes import (
    clear_message,
    message_detail,
    message_exists,
    raise_message,
)
from app.services.reciclaje import set_aside_words
from app.services.rutas import downed_roots, is_own_root, is_under, path_key, root_of
from app.services.sueltos import sweep
from app.services.tareas import (
    request_coverage_snapshot,
    request_lyric_import,
    runs_on_its_own,
    task_run,
)

log = get_logger("Reconciler")
TASK_NAME = "reconcile"
RECONCILE_LOCKS = (TASK_NAME, p6_escritura.TASK_NAME)
MESSAGE_REFUSED = "reconcile_refused"
MESSAGE_STALE = "reconcile_stale_data"
MESSAGE_PATH_MIGRATION = "path_migration_needs_confirmation"
MESSAGE_DUPLICATES = "duplicate_files_found"
_RUN_STATE_MESSAGES = (MESSAGE_REFUSED, MESSAGE_STALE)
_LIBRARY_FINDING_MESSAGES = (MESSAGE_PATH_MIGRATION, MESSAGE_DUPLICATES)
_SAMPLE_SIZE = 20


@dataclass(frozen=True, slots=True)
class Replacement:
    track_id: int
    old_file_id: int
    new_file_id: int
    old_path: str
    new_path: str
    old_codec: str | None = None
    new_codec: str | None = None


@dataclass
class ReconcileResult:
    status: RunStatus
    cataloged: int = 0
    uncataloged: int = 0
    moved: int = 0
    replaced: int = 0
    replacements: list[Replacement] = field(default_factory=list)
    duplicates: int = 0
    contested: int = 0
    released: int = 0
    tracks_with_file: int = 0
    tracks_pending: int = 0
    tracks_inconsistent: int = 0
    stale: bool = False
    needs_confirmation: bool = False
    migration_files: int = 0
    migration_pct: float = 0.0
    migration_threshold_pct: float = 0.0
    migration_from: str | None = None
    migration_to: str | None = None
    migration_with_lyrics: int = 0
    migration_lyrics_moved: int = 0
    lyrics_carried: int = 0
    lyrics_adopted: int = 0
    lyrics_orphaned: int = 0
    lyrics_missing: int = 0
    lyrics_rewritten: int = 0
    lyrics_still_pending: int = 0
    lyrics_set_aside: int = 0
    lyrics_set_aside_failed: int = 0
    lyrics_loose_matched: int = 0
    scope: str | None = None
    migration_sample: list[tuple[str, str]] = field(default_factory=list)
    artists_left_out: list[str] = field(default_factory=list)
    message: str | None = None

    @property
    def is_complete(self) -> bool:
        return self.status is RunStatus.COMPLETE


@dataclass(frozen=True, slots=True)
class Prerequisites:
    can_run: bool
    reason: str | None = None
    stale: bool = False
    only_synced_artists: bool = False
    sync_started_at: object | None = None
    scopes: tuple[str, ...] = ()
    roots_walked: tuple[str, ...] = ()
    roots_skipped: tuple[str, ...] = ()
    scope_paths: tuple[str, ...] = ()
    roots_walked_paths: tuple[str, ...] = ()
    roots_untrusted_paths: tuple[str, ...] = ()


async def reconcile(*, confirm_migration: bool = False) -> ReconcileResult:
    async with task_run(list(RECONCILE_LOCKS)) as outcome:
        result = await _reconcile(confirm_migration=confirm_migration)
        outcome.report(result.status, result.message)
    request_coverage_snapshot("reconciliation changed what coverage counts")
    if result.is_complete:
        request_lyric_import(result.lyrics_orphaned)
    return result


async def _reconcile(*, confirm_migration: bool) -> ReconcileResult:
    prerequisites = await _check_prerequisites()
    if not prerequisites.can_run:
        log.warning("Reconciliation refused: %s", prerequisites.reason)
        return await _finish(
            ReconcileResult(status=RunStatus.FAILED, message=prerequisites.reason),
            message_key=MESSAGE_REFUSED,
            level=MessageLevel.WARNING,
            examined_library=False,
        )
    result = ReconcileResult(
        status=RunStatus.COMPLETE,
        stale=prerequisites.stale,
        scope=", ".join(prerequisites.scopes) or None,
    )
    log.debug(
        "Prerequisites ok%s%s%s",
        ", stale data" if prerequisites.stale else "",
        ", synced artists only" if prerequisites.only_synced_artists else "",
        f", limited to {', '.join(prerequisites.scopes)}"
        if prerequisites.scopes
        else "",
    )
    async with session_scope() as session:
        files = await _load_files(session, prerequisites)
        tracks = await _load_tracks(session, prerequisites, result)
        await _adopt_moved_files(session, files, result, confirmed=confirm_migration)
        await _uncatalog_absent_without_track(session, files, result)
        claims = _match_files_to_tracks(
            files, tracks, result, partial_catalogue=prerequisites.only_synced_artists
        )
        await _release_handed_over_ids(session, files)
        sucesoras = await _successor_tracks(session, files)
        _detect_replacements(claims, files, result, sucesoras)
        _apply_track_states(tracks, files, result)
        artist_roots = list(
            await session.scalars(
                select(Artist.path_lower).where(Artist.path_lower.is_not(None))
            )
        )
        _count_duplicates(files, artist_roots, result)
        await _carry_lyrics_over_replacements(session, result)
        await _adopt_orphan_lyrics(session, files, result)
        result.lyrics_orphaned += await own_orphan_lyrics(session)
        result.lyrics_missing += await queue_missing_lyrics(session, files)
        await _record_replacements(session, result)
        await session.flush()
        por_escribir = [
            file_id
            for (file_id,) in await session.execute(
                select(FileLyrics.file_id).where(
                    FileLyrics.pending_write.is_(True),
                    in_values(FileLyrics.file_id, [item.id for item in files]),
                )
            )
        ]
    a_barrer = list(prerequisites.scope_paths) or list(prerequisites.roots_walked_paths)
    if por_escribir and (not runs_on_its_own(p6_escritura.TASK_NAME)):
        log.info(
            "%d lyric file(s) are left pending: %s is not allowed to run on its own",
            len(por_escribir),
            p6_escritura.TASK_NAME,
        )
        result.lyrics_still_pending = len(por_escribir)
    elif por_escribir:
        escritura = await p6_escritura.write_pending(file_ids=por_escribir)
        result.lyrics_rewritten = escritura.written
        result.lyrics_still_pending = (
            escritura.skipped_root_down + escritura.failed + escritura.not_writable
        )
        if not escritura.is_complete:
            result.status = escritura.status
            result.message = escritura.message
    await _apartar_sobrantes(a_barrer, result)
    if result.artists_left_out and result.message is None:
        result.message = _dicho_lo_que_quedo_fuera(result.artists_left_out)
        log.info("%s", result.message)
    log.info(
        "%d catalogued, %d uncataloged (%d lost a contest), %d moved, %d replaced, %d duplicates, %d identifiers released",
        result.cataloged,
        result.uncataloged,
        result.contested,
        result.moved,
        result.replaced,
        result.duplicates,
        result.released,
    )
    log.info(
        "Tracks: %d with file, %d pending, %d inconsistent",
        result.tracks_with_file,
        result.tracks_pending,
        result.tracks_inconsistent,
    )
    if result.lyrics_missing or result.lyrics_rewritten or result.lyrics_still_pending:
        log.info(
            "Lyrics: %d missing from disk, %d written, %d still pending",
            result.lyrics_missing,
            result.lyrics_rewritten,
            result.lyrics_still_pending,
        )
    if result.lyrics_set_aside or result.lyrics_loose_matched:
        log.info(
            "Loose .lrc: %d %s, %d left alone because they match an audio",
            result.lyrics_set_aside,
            set_aside_words()[0],
            result.lyrics_loose_matched,
        )
    if result.lyrics_set_aside_failed:
        log.warning(
            "Loose .lrc: %d could not be set aside and stay where they are",
            result.lyrics_set_aside_failed,
        )
    message_key = None
    level = MessageLevel.WARNING
    if result.needs_confirmation:
        message_key = MESSAGE_PATH_MIGRATION
    elif result.duplicates:
        message_key = MESSAGE_DUPLICATES
        level = MessageLevel.INFO
    elif result.stale:
        message_key = MESSAGE_STALE
    return await _finish(
        result,
        message_key=message_key,
        level=level,
        scope=", ".join(prerequisites.scopes) or None,
    )


def _lista_de_rutas(valor: object) -> list[str]:
    if not isinstance(valor, list):
        return []
    return [item for item in valor if isinstance(item, str) and item.strip()]


async def _check_prerequisites() -> Prerequisites:
    settings = get_app_settings()
    async with session_scope() as session:
        sync = await session.scalar(
            select(Task).where(Task.name == p1_sincronizacion.TASK_NAME)
        )
        scan = await session.scalar(
            select(Task).where(Task.name == p2_escaneo.TASK_NAME)
        )
        if sync is None or sync.last_finished_at is None:
            return Prerequisites(
                can_run=False,
                reason="The Lidarr sync has not run yet. Without the expected catalogue there is nothing to reconcile against.",
            )
        if scan is None or scan.last_finished_at is None:
            return Prerequisites(
                can_run=False,
                reason="The disk scan has not run yet. Without knowing what is on disk there is nothing to reconcile against.",
            )
        if scan.last_status is RunStatus.ABORTED:
            return Prerequisites(
                can_run=False,
                reason="The last scan aborted, so the disk data is not reliable. Run the scan before reconciling.",
            )
        if scan.last_status is RunStatus.FAILED:
            return Prerequisites(
                can_run=False,
                reason="The last scan failed, so the disk data is not reliable. Run the scan before reconciling.",
            )
        if scan.last_status is RunStatus.RUNNING:
            return Prerequisites(
                can_run=False,
                reason="The last scan did not finish — it is either still running or it was interrupted. Let it finish, or run it again, before reconciling.",
            )
        if sync.last_status is RunStatus.FAILED:
            return Prerequisites(
                can_run=False,
                reason="The last sync failed, so the expected catalogue is not reliable. Run the sync before reconciling.",
            )
        threshold = utcnow() - timedelta(hours=settings.reconcile_freshness_hours)
        stale = min(sync.last_finished_at, scan.last_finished_at) < threshold
        detail = scan.last_detail or {}
        if detail.get("full_scan", True):
            alcances: list[str] = []
        elif detail.get("scopes"):
            alcances = [item for item in detail["scopes"] if item]
        else:
            alcances = [detail["root"]] if detail.get("root") else []
        recorridas = tuple(
            (path_key(item) for item in detail.get("roots_walked") or () if item)
        )
        omitidas = tuple(
            (path_key(item) for item in detail.get("roots_skipped") or () if item)
        )
        sin_creer = {
            path_key(item) for item in detail.get("roots_untrusted") or () if item
        }
        return Prerequisites(
            can_run=True,
            stale=stale,
            only_synced_artists=sync.last_status is RunStatus.INCOMPLETE,
            sync_started_at=sync.last_run_at,
            scopes=tuple((path_key(item) for item in alcances)),
            roots_walked=recorridas,
            roots_skipped=omitidas,
            scope_paths=tuple((str(item) for item in alcances if item)),
            roots_walked_paths=tuple(
                (
                    str(item)
                    for item in _lista_de_rutas(detail.get("roots_walked"))
                    if path_key(item) not in sin_creer
                )
            ),
            roots_untrusted_paths=tuple(_lista_de_rutas(detail.get("roots_untrusted"))),
        )


async def _load_files(
    session: AsyncSession, prerequisites: Prerequisites
) -> list[File]:
    rows = list(await session.scalars(select(File)))
    return [
        row
        for row in rows
        if _in_scope(row.path_lower, prerequisites.scopes)
        and (_root_was_walked(row.path_lower, prerequisites) or _ausente_sin_raiz(row))
        and (not is_own_root(row.path) or row.status is FileStatus.MISSING)
    ]


def _ausente_sin_raiz(row: File) -> bool:
    return row.status is FileStatus.MISSING and root_of(row.path) is None


async def _apply_moves(
    session: AsyncSession, pairs: list[tuple[File, File]], result: ReconcileResult
) -> None:
    for origin, destination in pairs:
        destination.track_id = origin.track_id
        destination.lidarr_trackfile_id = origin.lidarr_trackfile_id
        destination.catalog_status = origin.catalog_status
        origin.status = FileStatus.MOVED
        origin.lidarr_trackfile_id = None
        if await _transfer_lyrics(session, origin, destination):
            result.migration_lyrics_moved += 1
        log.info(
            "File adopted by its audio hash: %s -> %s", origin.path, destination.path
        )
        await record_action(
            session,
            ActionType.RECONCILE_RUN,
            detail={"event": "file_moved", "from": origin.path, "to": destination.path},
        )
    result.moved += len(pairs)


async def _uncatalog_absent_without_track(
    session: AsyncSession, files: list[File], result: ReconcileResult
) -> None:
    absent = [
        item
        for item in files
        if item.status not in ON_DISK
        and item.track_id is not None
        and (item.catalog_status is CatalogStatus.CATALOGED)
    ]
    if not absent:
        return
    retired = set(
        await session.scalars(
            select(Track.id).where(
                in_values(Track.id, [item.track_id for item in absent]),
                Track.in_catalog.is_(False),
            )
        )
    )
    for item in absent:
        if item.track_id in retired:
            item.catalog_status = CatalogStatus.UNCATALOGED
            result.uncataloged += 1


async def _load_tracks(
    session: AsyncSession, prerequisites: Prerequisites, result: ReconcileResult
) -> list[Track]:
    query = select(Track).where(Track.in_catalog.is_(True))
    if prerequisites.only_synced_artists and prerequisites.sync_started_at is not None:
        query = (
            query.join(Track.album)
            .join(Artist)
            .where(
                or_(
                    Artist.last_synced_at >= prerequisites.sync_started_at,
                    Album.last_synced_at >= prerequisites.sync_started_at,
                )
            )
        )
        result.artists_left_out = await _left_out(session, prerequisites)
    rows = list(await session.scalars(query))
    return [
        row for row in rows if _evaluable(row.lidarr_file_path_lower, prerequisites)
    ]


def _dicho_lo_que_quedo_fuera(nombres: list[str], *, cuantos: int = 3) -> str:
    muestra = ", ".join(nombres[:cuantos])
    resto = len(nombres) - cuantos
    if resto > 0:
        muestra += f" and {resto} more"
    return f"Not reconciled: {muestra}. The last sync with Lidarr was interrupted before reaching them, and the next one will cover them."


def _evaluable(path_lower: str | None, prerequisites: Prerequisites) -> bool:
    return _in_scope(path_lower, prerequisites.scopes) and _root_was_walked(
        path_lower, prerequisites
    )


async def _left_out(session: AsyncSession, prerequisites: Prerequisites) -> list[str]:
    assert prerequisites.sync_started_at is not None
    inicio = prerequisites.sync_started_at
    filas = await session.execute(
        select(Artist.name, Track.lidarr_file_path_lower)
        .join(Album, Album.id == Track.album_id)
        .join(Artist, Artist.id == Album.artist_id)
        .where(
            Track.in_catalog.is_(True),
            or_(Artist.last_synced_at.is_(None), Artist.last_synced_at < inicio),
            or_(Album.last_synced_at.is_(None), Album.last_synced_at < inicio),
        )
    )
    return sorted({nombre for nombre, ruta in filas if _evaluable(ruta, prerequisites)})


def _in_scope(path_lower: str | None, scopes: tuple[str, ...]) -> bool:
    if not scopes:
        return True
    if not path_lower:
        return False
    return any((is_under(path_lower, scope) for scope in scopes))


def _root_was_walked(path_lower: str | None, prerequisites: Prerequisites) -> bool:
    if not prerequisites.roots_walked:
        return True
    if not path_lower:
        return True
    return any((is_under(path_lower, raiz) for raiz in prerequisites.roots_walked))


async def _adopt_moved_files(
    session: AsyncSession,
    files: list[File],
    result: ReconcileResult,
    *,
    confirmed: bool = False,
) -> None:
    present = [item for item in files if item.status is FileStatus.PRESENT]
    missing = [item for item in files if item.status is FileStatus.MISSING]
    if not missing:
        return
    by_hash: dict[str, File] = {}
    for item in missing:
        if item.audio_hash:
            by_hash.setdefault(item.audio_hash, item)
    pairs: list[tuple[File, File]] = []
    for item in present:
        if not item.audio_hash or item.track_id is not None:
            continue
        origin = by_hash.pop(item.audio_hash, None)
        if origin is not None:
            pairs.append((origin, item))
    consumados: list[tuple[File, File]] = []
    for item in present:
        if not item.audio_hash or item.track_id is None:
            continue
        origin = by_hash.pop(item.audio_hash, None)
        if origin is not None and origin is not item:
            consumados.append((origin, item))
    for origin, _destino in consumados:
        origin.status = FileStatus.MOVED
        origin.lidarr_trackfile_id = None
        log.info("Move already applied, closing the old row: %s", origin.path)
    if not pairs:
        return
    settings = get_app_settings()
    total = len(present) or 1
    a_ciegas = pairs
    destinos = [item.path_lower for _, item in pairs if item.path_lower]
    if destinos:
        explicados = set(
            await session.scalars(
                select(Track.lidarr_file_path_lower).where(
                    in_values(Track.lidarr_file_path_lower, destinos)
                )
            )
        )
        if explicados:
            a_ciegas = [par for par in pairs if par[1].path_lower not in explicados]
    proportion = 100 * len(a_ciegas) / total
    result.migration_files = len(a_ciegas)
    result.migration_pct = round(proportion, 1)
    result.migration_threshold_pct = settings.path_migration_confirm_pct
    result.migration_from, result.migration_to = _common_prefixes(a_ciegas)
    result.migration_sample = [
        (origin.path, destination.path)
        for origin, destination in a_ciegas[:_SAMPLE_SIZE]
    ]
    with_lyrics = 0
    for origin, _ in a_ciegas:
        if await _has_lyrics(session, origin.id):
            with_lyrics += 1
    result.migration_with_lyrics = with_lyrics
    if proportion > settings.path_migration_confirm_pct and (not confirmed):
        result.needs_confirmation = True
        explicados_pares = [par for par in pairs if par not in a_ciegas]
        aplicados = (
            f" The {len(explicados_pares)} that Lidarr's catalog explains were updated."
            if explicados_pares
            else ""
        )
        result.message = f"{len(a_ciegas)} of {total} files appear at new paths with the same content, and Lidarr's catalog does not explain the move. This looks like a whole-library migration, so **those were not moved**: it needs confirmation.{aplicados}"
        log.warning("Path migration not applied: %s", result.message)
        if explicados_pares:
            await _apply_moves(session, explicados_pares, result)
        return
    if confirmed and proportion > settings.path_migration_confirm_pct:
        log.warning(
            "Applying a migration of %d files (%.1f%%) on the user's confirmation",
            len(pairs),
            proportion,
        )
    await _apply_moves(session, pairs, result)


async def _transfer_lyrics(
    session: AsyncSession, origin: File, destination: File
) -> bool:
    link = await session.scalar(
        select(FileLyrics).where(FileLyrics.file_id == origin.id)
    )
    if link is None:
        return False
    existing = await session.scalar(
        select(FileLyrics).where(FileLyrics.file_id == destination.id)
    )
    if existing is not None:
        return False
    link.file_id = destination.id
    esperada = (
        txt_path_for(destination.path)
        if link.lrc_path is not None and is_plain_file(link.lrc_path)
        else lrc_path_for(destination.path)
    )
    link.pending_write = link.lrc_path_lower != path_key(esperada)
    letra = await session.get(Lyrics, link.lyrics_id)
    link.duration_gap_s = (
        p4_letras.reuse_gap(letra, destination.duration_s)
        if letra is not None and destination.duration_s
        else None
    )
    return True


async def _has_lyrics(session: AsyncSession, file_id: int) -> bool:
    return (
        await session.scalar(select(FileLyrics.id).where(FileLyrics.file_id == file_id))
        is not None
    )


def _common_prefixes(pairs: list[tuple[File, File]]) -> tuple[str | None, str | None]:
    if not pairs:
        return (None, None)
    prefixes = {
        (origin.path[: -len(suffix)], destination.path[: -len(suffix)])
        for origin, destination in pairs
        if (suffix := _common_suffix(origin.path, destination.path))
    }
    if len(prefixes) != 1:
        return (None, None)
    origin_prefix, destination_prefix = prefixes.pop()
    return (origin_prefix.rstrip("/") or "/", destination_prefix.rstrip("/") or "/")


def _common_suffix(first: str, second: str) -> str:
    length = 0
    for left, right in zip(reversed(first), reversed(second), strict=False):
        if left != right:
            break
        length += 1
    suffix = first[len(first) - length :] if length else ""
    cut = suffix.find("/")
    return suffix[cut:] if cut != -1 else ""


_BY_LIDARR_PATH = 1
_BY_TRACKFILE_ID = 2
_BY_PREVIOUS_MATCH = 3
_MATCH_NAMES = {
    _BY_LIDARR_PATH: "the path Lidarr reports",
    _BY_TRACKFILE_ID: "the file id Lidarr reports",
    _BY_PREVIOUS_MATCH: "a previous match",
}


async def _release_handed_over_ids(session: AsyncSession, files: list[File]) -> None:
    entregados = [
        (item, item.lidarr_trackfile_id)
        for item in files
        if item.lidarr_trackfile_id is not None
        and inspect(item).attrs.lidarr_trackfile_id.history.has_changes()
    ]
    for item, _numero in entregados:
        item.lidarr_trackfile_id = None
    await session.flush()
    for item, numero in entregados:
        item.lidarr_trackfile_id = numero


def _match_files_to_tracks(
    files: list[File],
    tracks: list[Track],
    result: ReconcileResult,
    *,
    partial_catalogue: bool = False,
) -> dict[int, list[tuple[int, File]]]:
    tracks_by_id = {track.id: track for track in tracks}
    by_trackfile = _index_tracks(
        tracks, lambda track: track.lidarr_trackfile_id, "file id"
    )
    by_path = _index_tracks(tracks, lambda track: track.lidarr_file_path_lower, "path")
    candidates: dict[int, list[tuple[int, File]]] = {}
    handed_out: dict[int, str] = {}
    for item in files:
        if item.status not in ON_DISK:
            if item.lidarr_trackfile_id is not None:
                item.lidarr_trackfile_id = None
                result.released += 1
            continue
        strength, track = _best_match(item, tracks_by_id, by_trackfile, by_path)
        if track is None:
            if partial_catalogue:
                continue
            item.track_id = None
            item.lidarr_trackfile_id = None
            item.catalog_status = CatalogStatus.UNCATALOGED
            result.uncataloged += 1
            continue
        candidates.setdefault(track.id, []).append((strength, item))
    for track_id, group in candidates.items():
        track = tracks_by_id[track_id]
        group.sort(key=lambda pair: (pair[0], -_known_since(pair[1]), pair[1].id))
        strength, winner = group[0]
        winner.track_id = track.id
        winner.catalog_status = CatalogStatus.CATALOGED
        winner.lost_track_id = None
        result.cataloged += 1
        if track.lidarr_trackfile_id in handed_out:
            other = handed_out[track.lidarr_trackfile_id]
            log.warning(
                "Lidarr reports file id %s on two tracks, %s and %s. %s keeps the track without it: that number can only belong to one file",
                track.lidarr_trackfile_id,
                other,
                track.title,
                winner.path,
            )
            winner.lidarr_trackfile_id = None
        else:
            winner.lidarr_trackfile_id = track.lidarr_trackfile_id
            if track.lidarr_trackfile_id is not None:
                handed_out[track.lidarr_trackfile_id] = track.title
        losers = [loser for _, loser in group[1:]]
        for loser in losers:
            loser.track_id = None
            loser.lost_track_id = track_id
            loser.lidarr_trackfile_id = None
            loser.catalog_status = CatalogStatus.UNCATALOGED
            result.uncataloged += 1
            result.contested += 1
        if losers:
            log.info(
                "%d files claim %s: %s wins by %s, %s stay uncataloged",
                len(group),
                track.title,
                winner.path,
                _MATCH_NAMES[strength],
                named([loser.path for loser in losers]),
            )
    return candidates


def _index_tracks(
    tracks: list[Track], key_of: Callable[[Track], Any], what: str
) -> dict[Any, Track]:
    index: dict[Any, Track] = {}
    for track in tracks:
        key = key_of(track)
        if not key:
            continue
        if key in index:
            log.warning(
                "Two catalogued tracks report the same %s (%s): tracks %d and %d, both titled %s. The first keeps it, so the second cannot be matched by that criterion",
                what,
                key,
                index[key].id,
                track.id,
                track.title,
            )
            continue
        index[key] = track
    return index


def _known_since(item: File) -> float:
    stamp = item.hashed_at or item.created_at
    return stamp.timestamp() if stamp is not None else 0.0


def _best_match(
    item: File,
    tracks_by_id: dict[int, Track],
    by_trackfile: dict[int, Track],
    by_path: dict[str, Track],
) -> tuple[int, Track | None]:
    track = by_path.get(item.path_lower)
    if track is not None:
        return (_BY_LIDARR_PATH, track)
    if item.lidarr_trackfile_id:
        track = by_trackfile.get(item.lidarr_trackfile_id)
        if track is not None:
            return (_BY_TRACKFILE_ID, track)
    if item.track_id is not None:
        track = tracks_by_id.get(item.track_id)
        if track is not None:
            return (_BY_PREVIOUS_MATCH, track)
    return (_BY_PREVIOUS_MATCH, None)


def _detect_replacements(
    claims: dict[int, list[tuple[int, File]]],
    files: list[File],
    result: ReconcileResult,
    sucesoras: dict[int, int] | None = None,
) -> None:
    for track_id, group in claims.items():
        if len(group) < 2:
            continue
        candidates = [
            (strength, item)
            for strength, item in group
            if item.status is FileStatus.PRESENT
        ]
        if len(candidates) < 2:
            continue
        hashes = {item.audio_hash for _, item in candidates if item.audio_hash}
        if len(hashes) < 2:
            continue
        winner_strength, winner = candidates[0]
        for loser_strength, loser in candidates[1:]:
            if winner_strength != loser_strength:
                continue
            loser.status = FileStatus.REPLACED
            loser.replaced_by_id = winner.id
            result.replaced += 1
            result.replacements.append(
                Replacement(
                    track_id=track_id,
                    old_file_id=loser.id,
                    new_file_id=winner.id,
                    old_path=loser.path,
                    new_path=winner.path,
                    old_codec=loser.codec,
                    new_codec=winner.codec,
                )
            )
            log.info(
                "%s was replaced by %s for the same track", loser.path, winner.path
            )
    _detect_replacements_of_absent(claims, files, result, sucesoras or {})


async def _successor_tracks(session: AsyncSession, files: list[File]) -> dict[int, int]:
    pistas = {
        item.track_id if item.track_id is not None else item.lost_track_id
        for item in files
        if item.status is FileStatus.MISSING
    } - {None}
    if not pistas:
        return {}
    vieja = aliased(Track)
    filas = await session.execute(
        select(vieja.id, Track.id)
        .join(
            Track,
            and_(
                Track.album_id == vieja.album_id,
                Track.recording_mbid == vieja.recording_mbid,
                Track.in_catalog.is_(True),
            ),
        )
        .where(
            in_values(vieja.id, pistas),
            vieja.in_catalog.is_(False),
            vieja.recording_mbid.is_not(None),
        )
    )
    candidatas: dict[int, set[int]] = {}
    for vieja_id, nueva_id in filas:
        candidatas.setdefault(vieja_id, set()).add(nueva_id)
    return {
        vieja_id: next(iter(nuevas))
        for vieja_id, nuevas in candidatas.items()
        if len(nuevas) == 1
    }


def _detect_replacements_of_absent(
    claims: dict[int, list[tuple[int, File]]],
    files: list[File],
    result: ReconcileResult,
    sucesoras: dict[int, int],
) -> None:
    absent: dict[int, list[File]] = {}
    for item in files:
        if item.status is not FileStatus.MISSING:
            continue
        pista = item.track_id if item.track_id is not None else item.lost_track_id
        if pista is not None:
            absent.setdefault(sucesoras.get(pista, pista), []).append(item)
    if not absent:
        return
    for track_id, group in claims.items():
        leftovers = absent.get(track_id)
        if not leftovers:
            continue
        winner = next(
            (item for _, item in group if item.status is FileStatus.PRESENT), None
        )
        if winner is None:
            continue
        for old in leftovers:
            if old.audio_hash and old.audio_hash == winner.audio_hash:
                log.debug(
                    "%s is absent with the same audio as %s: a move, not a replacement, so it keeps its state",
                    old.path,
                    winner.path,
                )
                continue
            old.status = FileStatus.REPLACED
            old.replaced_by_id = winner.id
            result.replaced += 1
            result.replacements.append(
                Replacement(
                    track_id=track_id,
                    old_file_id=old.id,
                    new_file_id=winner.id,
                    old_path=old.path,
                    new_path=winner.path,
                    old_codec=old.codec,
                    new_codec=winner.codec,
                )
            )
            log.info(
                "%s is gone and %s took its place for the same track",
                old.path,
                winner.path,
            )


async def _apartar_sobrantes(alcance: list[str], result: ReconcileResult) -> None:
    async with session_scope() as session:
        sueltos = await sweep(session, alcance)
    for suelto in sueltos:
        if suelto.ambiguo:
            result.lyrics_loose_matched += 1
            continue
        if suelto.audio is not None:
            result.lyrics_loose_matched += 1
            log.info(
                "The loose .lrc %r matches %r, so it was left alone",
                str(suelto.lrc),
                str(suelto.audio),
            )
            continue
        async with session_scope() as session:
            hecho = await descartes.set_aside_unknown(
                session,
                suelto.lrc,
                unattended=True,
                action=ActionType.LRC_RECYCLED,
                reason=DiscardReason.LOOSE,
            )
        if "refused" in hecho:
            if hecho["refused"] != "lidarr_manages_it":
                result.lyrics_set_aside_failed += 1
            continue
        result.lyrics_set_aside += 1


async def queue_missing_lyrics(session: AsyncSession, files: list[File]) -> int:
    presentes = {item.id: item for item in files if item.status is FileStatus.PRESENT}
    if not presentes:
        return 0
    marcadas = 0
    filas = await session.execute(
        select(FileLyrics, Lyrics)
        .join(Lyrics, FileLyrics.lyrics_id == Lyrics.id)
        .where(
            in_values(FileLyrics.file_id, presentes),
            or_(Lyrics.source.is_not(None), Lyrics.status.in_(INSTRUMENTAL_STATUSES)),
        )
    )
    for link, letra in filas:
        if link.pending_write:
            continue
        item = presentes[link.file_id]
        destino = lyric_destination(
            item.path,
            has_synced=bool(letra.synced_content),
            has_plain=bool(letra.plain_content),
            instrumental=coverage_bucket(letra.status) == "instrumental",
        )
        if destino is None or item.has_lrc:
            continue
        if (
            is_plain_file(destino)
            and await asyncio.to_thread(lrc_on_disk, item.path, destino) is not False
        ):
            continue
        link.pending_write = True
        marcadas += 1
        log.info("Queueing a rewrite for %s: no lyric file where it belongs", item.path)
    return marcadas


async def requeue_missing_on_disk(file_ids: list[int]) -> int:
    if not file_ids:
        return 0
    caidas = await asyncio.to_thread(downed_roots)
    async with session_scope() as session:
        files = list(
            await session.scalars(
                select(File).where(
                    in_values(File.id, file_ids), File.status == FileStatus.PRESENT
                )
            )
        )
        vinculos = {
            link.file_id: link
            for link in await session.scalars(
                select(FileLyrics).where(
                    in_values(FileLyrics.file_id, [item.id for item in files])
                )
            )
        }
        faltan: list[File] = []
        for item in files:
            raiz = root_of(item.path)
            if raiz is None or raiz in caidas:
                continue
            link = vinculos.get(item.id)
            escrita = link.lrc_path if link is not None else None
            if await asyncio.to_thread(lrc_on_disk, item.path, escrita) is not False:
                continue
            p2_escaneo.forget_lrc(item)
            if link is not None and escrita is not None:
                link.lrc_path = None
                link.lrc_path_lower = None
            faltan.append(item)
        return await queue_missing_lyrics(session, faltan)


async def own_orphan_lyrics(session: AsyncSession) -> int:
    dueños = {
        ruta for (ruta,) in await session.execute(select(FileLyrics.lrc_path_lower))
    }
    con_letra = {
        file_id for (file_id,) in await session.execute(select(FileLyrics.file_id))
    }
    huerfanas = 0
    for item in await session.scalars(
        select(File).where(File.status == FileStatus.PRESENT, File.has_lrc.is_(True))
    ):
        if item.id in con_letra or not is_own_root(item.path):
            continue
        if path_key(lrc_path_for(item.path)) not in dueños:
            huerfanas += 1
    return huerfanas


async def _adopt_orphan_lyrics(
    session: AsyncSession, files: list[File], result: ReconcileResult
) -> None:
    await session.flush()
    dueños = {
        ruta for (ruta,) in await session.execute(select(FileLyrics.lrc_path_lower))
    }
    con_letra = {
        file_id for (file_id,) in await session.execute(select(FileLyrics.file_id))
    }
    for item in files:
        if item.status is not FileStatus.PRESENT or item.id in con_letra:
            continue
        txt = path_key(txt_path_for(item.path))
        plana = txt in dueños
        if plana:
            esperada = txt
        elif item.has_lrc:
            esperada = path_key(lrc_path_for(item.path))
            if esperada not in dueños:
                result.lyrics_orphaned += 1
                log.info("The .lrc next to %s is not registered by anyone", item.path)
                continue
        else:
            continue
        link = await session.scalar(
            select(FileLyrics).where(FileLyrics.lrc_path_lower == esperada)
        )
        if link is None:
            continue
        anterior = await session.get(File, link.file_id)
        if anterior is not None and anterior.status is FileStatus.PRESENT:
            log.debug(
                "The .lrc of %s still belongs to %s, which is present",
                item.path,
                anterior.path,
            )
            continue
        link.file_id = item.id
        link.pending_write = not plana and (not item.lrc_valid)
        letra = await session.get(Lyrics, link.lyrics_id)
        link.duration_gap_s = (
            p4_letras.reuse_gap(letra, item.duration_s)
            if letra is not None and item.duration_s
            else None
        )
        result.lyrics_adopted += 1
        log.info("Orphan lyric adopted: %s now owns %s", item.path, link.lrc_path)


async def _carry_lyrics_over_replacements(
    session: AsyncSession, result: ReconcileResult
) -> None:
    for item in result.replacements:
        old = await session.get(File, item.old_file_id)
        new = await session.get(File, item.new_file_id)
        if old is None or new is None:
            log.warning(
                "Cannot carry the lyric over: file %s or %s is no longer there",
                item.old_file_id,
                item.new_file_id,
            )
            continue
        if await _transfer_lyrics(session, old, new):
            result.lyrics_carried += 1
            log.info("Lyric carried over from %s to %s", old.path, new.path)


async def _record_replacements(session: AsyncSession, result: ReconcileResult) -> None:
    if not result.replacements:
        return
    ids = {item.track_id for item in result.replacements if item.track_id}
    albums = {
        track_id: title
        for track_id, title in await session.execute(
            select(Track.id, Album.title)
            .join(Album, Album.id == Track.album_id)
            .where(in_values(Track.id, ids))
        )
    }
    for item in result.replacements:
        viejo = await session.get(File, item.old_file_id)
        nuevo = await session.get(File, item.new_file_id)
        detalle = {
            "old_path": item.old_path,
            "new_path": item.new_path,
            "old_format": Path(item.old_path).suffix.lstrip(".").lower(),
            "new_format": Path(item.new_path).suffix.lstrip(".").lower(),
            "old_codec": item.old_codec,
            "new_codec": item.new_codec,
            "old_bit_depth": viejo.bit_depth if viejo else None,
            "new_bit_depth": nuevo.bit_depth if nuevo else None,
            "old_sample_rate": viejo.sample_rate if viejo else None,
            "new_sample_rate": nuevo.sample_rate if nuevo else None,
        }
        await record_action(
            session,
            ActionType.FILE_REPLACED,
            entity_type=EntityType.FILE,
            entity_id=item.new_file_id,
            detail={
                **detalle,
                "album": albums.get(item.track_id),
                "old_file_id": item.old_file_id,
            },
        )
        await record_replaced(session, viejo, nuevo)
    log.info("%d file(s) were replaced; see History", len(result.replacements))


def _count_duplicates(
    files: list[File], artist_roots: list[str], result: ReconcileResult
) -> None:
    groups: dict[str, list[Copy]] = {}
    for item in files:
        if item.status is FileStatus.PRESENT and item.audio_hash:
            groups.setdefault(item.audio_hash, []).append(
                Copy(
                    file_id=item.id,
                    path_lower=item.path_lower or "",
                    cataloged=item.catalog_status is CatalogStatus.CATALOGED,
                )
            )
    result.duplicates = sum(
        (
            classify(copies, artist_roots).extra
            for copies in groups.values()
            if len(copies) > 1
        )
    )


def _apply_track_states(
    tracks: list[Track], files: list[File], result: ReconcileResult
) -> None:
    with_file = {
        item.track_id
        for item in files
        if item.track_id is not None and item.status is FileStatus.PRESENT
    }
    for track in tracks:
        if track.id in with_file:
            track.status = TrackStatus.WITH_FILE
            result.tracks_with_file += 1
        elif track.has_file:
            track.status = TrackStatus.INCONSISTENT
            result.tracks_inconsistent += 1
        else:
            track.status = TrackStatus.PENDING
            result.tracks_pending += 1


async def _finish(
    result: ReconcileResult,
    *,
    message_key: str | None,
    level: MessageLevel = MessageLevel.WARNING,
    scope: str | None = None,
    examined_library: bool = True,
) -> ReconcileResult:
    async with session_scope() as session:
        await record_action(
            session,
            ActionType.RECONCILE_RUN,
            detail={
                "status": result.status.value,
                "cataloged": result.cataloged,
                "uncataloged": result.uncataloged,
                "contested": result.contested,
                "released": result.released,
                "moved": result.moved,
                "replaced": result.replaced,
                "duplicates": result.duplicates,
                "tracks_with_file": result.tracks_with_file,
                "tracks_pending": result.tracks_pending,
                "tracks_inconsistent": result.tracks_inconsistent,
                "stale": result.stale,
                "message": result.message,
            },
        )
        detail = {
            "detail": result.message,
            "duplicates": result.duplicates or None,
            "migration_files": result.migration_files or None,
            "migration_pct": result.migration_pct or None,
            "migration_threshold_pct": result.migration_threshold_pct or None,
            "migration_from": result.migration_from,
            "migration_to": result.migration_to,
            "migration_with_lyrics": result.migration_with_lyrics or None,
            "migration_sample": result.migration_sample or None,
            "scope": scope,
        }
        for key in _RUN_STATE_MESSAGES:
            if key == message_key:
                await raise_message(session, key, level=level, detail=detail)
            else:
                await clear_message(session, key)
        for key in _LIBRARY_FINDING_MESSAGES:
            if not examined_library:
                continue
            if key == message_key:
                if scope is not None and await message_exists(session, key):
                    log.debug("Leaving the existing %s message untouched", key)
                    continue
                await raise_message(session, key, level=level, detail=detail)
            elif scope is None:
                await clear_message(session, key)
            elif await _el_aviso_habla_de_este_alcance(session, key, scope):
                log.info("Scoped run cleared %s, raised by the same scope", key)
                await clear_message(session, key)
            else:
                log.debug(
                    "Scoped run found no %s in %s, so the message stands", key, scope
                )
    return result


async def _el_aviso_habla_de_este_alcance(
    session: AsyncSession, key: str, scope: str
) -> bool:
    detail = await message_detail(session, key)
    return bool(detail) and detail.get("scope") == scope


__all__ = [
    "MESSAGE_DUPLICATES",
    "MESSAGE_PATH_MIGRATION",
    "MESSAGE_REFUSED",
    "MESSAGE_STALE",
    "TASK_NAME",
    "ReconcileResult",
    "reconcile",
]
