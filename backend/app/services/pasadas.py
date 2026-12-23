from __future__ import annotations
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession as Session
from app.clients.lidarr import ArtistNotInLidarr
from app.core.registro import get_logger
from app.db.base import in_values
from app.db.enums import HUMAN_SOURCES, ON_DISK, FileStatus
from app.db.models import Album, Artist, File, FileLyrics, Lyrics, Track
from app.db.session import session_scope
from app.processes import (
    p1_sincronizacion,
    p2_escaneo,
    p3_reconciliacion,
    p4_letras,
    p6_escritura,
    p7_mantenimiento,
)
from app.services.mundos import in_lookup_scope
from app.services.rutas import album_folder_of, path_key
from app.services.tareas import (
    ExpectedStop,
    report_progress,
    request_coverage_snapshot,
    request_lyric_import,
    task_run,
)

log = get_logger("Api")


class NoFolderToScan(ExpectedStop):
    pass


class ArtistGone(ExpectedStop):
    pass


TASK_REFRESH = "refresh"
REFRESH_LOCKS = (
    TASK_REFRESH,
    p1_sincronizacion.TASK_NAME,
    p2_escaneo.TASK_NAME,
    p3_reconciliacion.TASK_NAME,
    p6_escritura.TASK_NAME,
    p7_mantenimiento.TASK_COVERAGE,
)
_STAGES = (
    "Reading the catalogue from Lidarr",
    "Reading & hashing files from disk",
    "Reconciling",
    "Taking the coverage snapshot",
)


async def refresh_pass(
    sync: Callable[[], Awaitable[p1_sincronizacion.SyncResult]] | None,
    *,
    folder: Callable[[Session], Awaitable[list[str] | None]] | None,
    what: str,
) -> dict[str, Any]:
    async with task_run(list(REFRESH_LOCKS)) as outcome:
        sync_result = None
        if sync is not None:
            _stage(1, what)
            try:
                sync_result = await sync()
            except ArtistNotInLidarr as error:
                raise ArtistGone(str(error)) from error
        destino: list[str] | None = None
        if folder is not None:
            async with session_scope() as session:
                destino = await folder(session)
            if not destino:
                raise NoFolderToScan(
                    "Lidarr reports no folder for this, and no file of it is on disk either, so there is nothing to scan."
                )
        _stage(2, destino[0] if destino else "the whole library")
        scan = await p2_escaneo.scan_library(destino)
        reconcile = None
        if scan.is_complete:
            _stage(3, destino[0] if destino else "the whole library")
            reconcile = await p3_reconciliacion.reconcile()
        coverage = None
        if reconcile is not None:
            _stage(4, destino[0] if destino else "the whole library")
            coverage = await p7_mantenimiento.capture_coverage()
        result: dict[str, Any] = {
            "sync": None if sync_result is None else sync_summary(sync_result),
            "scan": {
                "status": scan.status.value,
                "files_seen": scan.files_seen,
                "files_new": scan.files_new,
                "files_updated": scan.files_updated,
                "message": scan.message,
            },
            "reconcile": None
            if reconcile is None
            else {
                "status": reconcile.status.value,
                "cataloged": reconcile.cataloged,
                "uncataloged": reconcile.uncataloged,
                "replaced": reconcile.replaced,
                "moved": reconcile.moved,
                "lyrics_carried": reconcile.lyrics_carried,
                "lyrics_adopted": reconcile.lyrics_adopted,
                "lyrics_orphaned": reconcile.lyrics_orphaned,
                "lyrics_missing": reconcile.lyrics_missing,
                "lyrics_rewritten": reconcile.lyrics_rewritten,
                "lyrics_still_pending": reconcile.lyrics_still_pending,
                "lyrics_set_aside": reconcile.lyrics_set_aside,
                "lyrics_set_aside_failed": reconcile.lyrics_set_aside_failed,
                "message": reconcile.message,
            },
            "coverage_snapshot": None if coverage is None else coverage.status.value,
        }
        outcome.report(
            scan.status if reconcile is None else reconcile.status,
            scan.message if reconcile is None else reconcile.message,
        )
    if reconcile is not None and reconcile.is_complete:
        request_lyric_import(reconcile.lyrics_orphaned)
    return result


def _stage(numero: int, detalle: str) -> None:
    report_progress(
        TASK_REFRESH,
        phase=_STAGES[numero - 1],
        detail=detalle,
        step=numero,
        steps=len(_STAGES),
    )


def sync_summary(result: p1_sincronizacion.SyncResult) -> dict[str, Any]:
    return {
        "status": result.status.value,
        "albums": result.albums,
        "tracks": result.tracks,
        "covers": result.covers,
    }


_SEARCH_STAGES = ("search", "matches", "disk")


def _search_stage(numero: int, cuantos: int) -> None:
    report_progress(
        p4_letras.TASK_NAME,
        phase=_SEARCH_STAGES[numero - 1],
        detail=f"{cuantos} files",
        step=numero,
        steps=len(_SEARCH_STAGES),
    )


async def search_files(
    file_ids: list[int], *, force: bool = False, replace_manual: bool = False
) -> dict[str, Any]:
    if not file_ids:
        return {
            "files": 0,
            "queries": 0,
            "written": 0,
            "skipped_existing_lrc": 0,
            "restored": 0,
        }
    options = p4_letras.ForceOptions(replace_manual=replace_manual) if force else None
    antes = await _shared_lyrics(file_ids)
    hermanos = _of_your_lyrics(antes)
    async with task_run([p4_letras.TASK_NAME, p6_escritura.TASK_NAME]):
        _search_stage(1, len(file_ids))
        restored = await p3_reconciliacion.requeue_missing_on_disk(file_ids)
        resolved = await p4_letras.resolve_lyrics(file_ids=file_ids, force=options)
        _search_stage(2, len(file_ids))
        pedidos = set(file_ids)
        also = [
            f
            for f in await p4_letras.propagate_to_same_recording(file_ids)
            if f not in pedidos
        ]
        _search_stage(3, len(file_ids) + len(also))
        manual = bool(options and options.replace_manual)
        written = await p6_escritura.write_pending(
            file_ids=file_ids, replace_manual=manual, replace_foreign=True
        )
        if also:
            ajenos = await p6_escritura.write_pending(file_ids=also)
            written.written += ajenos.written
            written.skipped_protected += ajenos.skipped_protected
        cambiados = await _changed_since(antes)
        if cambiados:
            await _queue(cambiados)
            otros = await p6_escritura.write_pending(file_ids=cambiados)
            written.written += otros.written
            if otros.written:
                log.info(
                    "%d other file(s) of the same song got its new lyric too",
                    otros.written,
                )
    if resolved.linked:
        request_coverage_snapshot(f"{resolved.linked} lyric(s) resolved")
    p6_escritura.request_turns_after_writing(written)
    return {
        "files": len(file_ids),
        "queries": resolved.queries,
        "synced": resolved.synced,
        "plain": resolved.plain,
        "instrumental": resolved.instrumental,
        "not_found": resolved.not_found,
        "skipped_existing_lrc": resolved.skipped_existing_lrc,
        "restored": restored,
        "written": written.written,
        "protected": written.skipped_protected + resolved.skipped_manual,
        "shared_with": len(hermanos),
        "message": resolved.message,
    }


_Estado = tuple[Any, str | None, str | None]


async def _shared_lyrics(
    file_ids: Sequence[int],
) -> dict[int, tuple[_Estado, list[int]]]:
    pedidos = set(file_ids)
    async with session_scope() as session:
        estado: dict[int, _Estado] = {
            lyric_id: (fuente, sincronizada, plana)
            for lyric_id, fuente, sincronizada, plana in await session.execute(
                select(Lyrics.id, Lyrics.source)
                .add_columns(Lyrics.synced_content, Lyrics.plain_content)
                .join(FileLyrics, FileLyrics.lyrics_id == Lyrics.id)
                .where(in_values(FileLyrics.file_id, file_ids))
            )
        }
        if not estado:
            return {}
        otros: dict[int, list[int]] = {lyric_id: [] for lyric_id in estado}
        for lyric_id, file_id, ruta, catalogo in await session.execute(
            select(FileLyrics.lyrics_id, File.id, File.path, File.catalog_status)
            .join(File, File.id == FileLyrics.file_id)
            .where(
                in_values(FileLyrics.lyrics_id, estado),
                File.status == FileStatus.PRESENT,
            )
        ):
            if file_id not in pedidos and in_lookup_scope(ruta, catalogo, manual=True):
                otros[lyric_id].append(file_id)
    return {
        lyric_id: (estado[lyric_id], quienes)
        for lyric_id, quienes in otros.items()
        if quienes
    }


async def _changed_since(antes: dict[int, tuple[_Estado, list[int]]]) -> list[int]:
    cambiados: list[int] = []
    async with session_scope() as session:
        for lyric_id, (como_estaba, quienes) in antes.items():
            letra = await session.get(Lyrics, lyric_id)
            if letra is None:
                continue
            if (letra.source, letra.synced_content, letra.plain_content) != como_estaba:
                cambiados.extend(quienes)
    return sorted(set(cambiados))


def _of_your_lyrics(compartidas: dict[int, tuple[_Estado, list[int]]]) -> list[int]:
    return sorted(
        {
            otro
            for (fuente, _s, _p), otros in compartidas.values()
            if fuente in HUMAN_SOURCES
            for otro in otros
        }
    )


async def files_sharing_your_lyrics(file_ids: Sequence[int]) -> list[int]:
    return _of_your_lyrics(await _shared_lyrics(file_ids))


async def _queue(file_ids: Sequence[int]) -> None:
    async with session_scope() as session:
        for link in await session.scalars(
            select(FileLyrics).where(in_values(FileLyrics.file_id, file_ids))
        ):
            link.pending_write = True


async def artist_folders(session: Session, artist_id: int) -> list[str] | None:
    artist = await session.get(Artist, artist_id)
    if artist is None:
        return None
    carpetas = await _carpetas_del_catalogo(session, Album.artist_id == artist_id)
    teniamos = await _carpetas_que_ya_teniamos(session, Album.artist_id == artist_id)
    return _sin_repetir([artist.path or None, *carpetas, *teniamos])


async def artist_file_ids(session: Session, artist_id: int) -> list[int]:
    rows = await session.scalars(
        select(File.id)
        .join(Track, File.track_id == Track.id)
        .join(Album, Track.album_id == Album.id)
        .where(Album.artist_id == artist_id, File.status == FileStatus.PRESENT)
    )
    return list(rows)


async def album_file_ids(session: Session, album_id: int) -> list[int]:
    rows = await session.scalars(
        select(File.id)
        .join(Track, File.track_id == Track.id)
        .where(Track.album_id == album_id, File.status == FileStatus.PRESENT)
    )
    return list(rows)


async def album_folders(session: Session, album_id: int) -> list[str] | None:
    album = await session.get(Album, album_id)
    declarada = album.path if album is not None else None
    carpetas = await _carpetas_del_catalogo(session, Track.album_id == album_id)
    teniamos = await _carpetas_que_ya_teniamos(session, Track.album_id == album_id)
    if declarada or carpetas or teniamos:
        return _sin_repetir([declarada or None, *carpetas, *teniamos])
    path = await session.scalar(
        select(File.path)
        .join(Track, File.track_id == Track.id)
        .where(Track.album_id == album_id, File.status == FileStatus.PRESENT)
        .limit(1)
    )
    if not path:
        return None
    return [album_folder_of(path)]


async def _carpetas_del_catalogo(session: Session, condicion: Any) -> list[str]:
    filas = await session.scalars(
        select(Track.lidarr_file_path)
        .join(Album, Album.id == Track.album_id)
        .where(condicion, Track.lidarr_file_path.is_not(None))
    )
    return [str(Path(ruta).parent) for ruta in filas if ruta]


async def _carpetas_que_ya_teniamos(session: Session, condicion: Any) -> list[str]:
    filas = await session.scalars(
        select(File.path)
        .join(Track, File.track_id == Track.id)
        .join(Album, Album.id == Track.album_id)
        .where(condicion, File.status.in_(ON_DISK))
    )
    return [str(Path(ruta).parent) for ruta in filas if ruta]


def _sin_repetir(carpetas: Sequence[str | None]) -> list[str]:
    vistas: dict[str, str] = {}
    for carpeta in carpetas:
        if carpeta:
            vistas.setdefault(path_key(carpeta), carpeta)
    return list(vistas.values())
