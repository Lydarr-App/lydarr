from __future__ import annotations
from collections.abc import Awaitable, Callable
from typing import Any
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from app.api.deps import BATCH_MAX, Session
from app.clients.lidarr import LidarrAuthError, LidarrBusy, LidarrError, LidarrNotFound
from app.core.registro import get_logger
from app.db.base import RowId
from app.db.enums import FileStatus
from app.db.models import Album, Artist, File
from app.processes import p1_sincronizacion, p2_escaneo, p3_reconciliacion, p4_letras
from app.services.pasadas import (
    ArtistGone,
    NoFolderToScan,
    album_file_ids,
    album_folders,
    artist_file_ids,
    artist_folders,
    files_sharing_your_lyrics,
    refresh_pass,
    search_files,
)
from app.services.rutas import album_folder_of
from app.services.tareas import TaskBusy

router = APIRouter(tags=["actions"])
log = get_logger("Api")


@router.post(
    "/refresh", summary="Refresh the whole library: Lidarr catalogue, disk and state"
)
async def refresh_library() -> dict[str, Any]:
    return await _refresh(
        p1_sincronizacion.sync_catalog, folder=None, what="the whole library"
    )


@router.post("/artists/{artist_id}/refresh", summary="Refresh one artist")
async def refresh_artist(artist_id: RowId, session: Session) -> dict[str, Any]:
    artist = await session.get(Artist, artist_id)
    if artist is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Artist not found")
    if artist.lidarr_id is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "This artist does not come from Lidarr, so there is nothing to refresh.",
        )
    if not artist.path:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Lidarr reports no folder for this artist, so there is nothing to scan.",
        )
    lidarr_id, mbid = (artist.lidarr_id, artist.mbid)
    nombre = artist.name
    return await _refresh(
        lambda: p1_sincronizacion.sync_artist(lidarr_id, mbid=mbid),
        folder=lambda s: artist_folders(s, artist_id),
        what=f"artist {nombre}",
    )


@router.post("/albums/{album_id}/refresh", summary="Refresh one album")
async def refresh_album(album_id: RowId, session: Session) -> dict[str, Any]:
    album = await session.get(Album, album_id)
    if album is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
    artist = await session.get(Artist, album.artist_id)
    if album.lidarr_id is None or artist is None or artist.lidarr_id is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "This album does not come from Lidarr, so there is nothing to refresh.",
        )
    album_lidarr_id, artist_lidarr_id = (album.lidarr_id, artist.lidarr_id)
    album_mbid, artist_mbid = (album.mbid, artist.mbid)
    titulo = album.title
    return await _refresh(
        lambda: p1_sincronizacion.sync_album(
            album_lidarr_id,
            artist_lidarr_id,
            artist_mbid=artist_mbid,
            album_mbid=album_mbid,
        ),
        folder=lambda s: album_folders(s, album_id),
        what=f"album {titulo}",
    )


async def _refresh(
    sync: Callable[[], Awaitable[p1_sincronizacion.SyncResult]],
    *,
    folder: Callable[[Session], Awaitable[list[str] | None]] | None,
    what: str,
) -> dict[str, Any]:
    log.info("Refresh requested for %s", what)
    try:
        return await _run_sync(refresh_pass(sync, folder=folder, what=what))
    except NoFolderToScan as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from error
    except ArtistGone as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    except TaskBusy as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error


async def _run_sync(coroutine: Any) -> Any:
    try:
        return await coroutine
    except LidarrAuthError as error:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from error
    except LidarrNotFound as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    except LidarrBusy as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    except LidarrError as error:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from error


class GroupSearchRequest(BaseModel):
    again: bool = False
    replace_manual: bool = False


async def _search_group(
    file_ids: list[int], body: GroupSearchRequest | None
) -> dict[str, Any]:
    again = bool(body and body.again)
    return await _search(
        file_ids, force=again, replace_manual=again and bool(body.replace_manual)
    )


async def _preview(file_ids: list[int]) -> dict[str, Any]:
    vista = await p4_letras.preview_research(file_ids)
    return {
        "total": vista.total,
        "without_lyrics": vista.without_lyrics,
        "with_fetched_lyrics": vista.with_fetched_lyrics,
        "with_manual_lyrics": vista.with_manual_lyrics,
        "settled_by_you": vista.settled_by_you,
        "with_synced_lyrics": vista.with_synced_lyrics,
        "shared_with": len(await files_sharing_your_lyrics(file_ids)),
    }


@router.post(
    "/artists/{artist_id}/search-lyrics",
    summary="Search lyrics for an artist's files, or search them all again",
)
async def search_artist_lyrics(
    artist_id: RowId, session: Session, body: GroupSearchRequest | None = None
) -> dict[str, Any]:
    if await session.get(Artist, artist_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Artist not found")
    return await _search_group(await artist_file_ids(session, artist_id), body)


@router.get(
    "/artists/{artist_id}/search-lyrics/preview",
    summary="What searching an artist's lyrics again would touch",
)
async def preview_artist_lyrics(artist_id: RowId, session: Session) -> dict[str, Any]:
    if await session.get(Artist, artist_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Artist not found")
    return await _preview(await artist_file_ids(session, artist_id))


@router.post(
    "/albums/{album_id}/search-lyrics",
    summary="Search lyrics for an album's files, or search them all again",
)
async def search_album_lyrics(
    album_id: RowId, session: Session, body: GroupSearchRequest | None = None
) -> dict[str, Any]:
    if await session.get(Album, album_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
    return await _search_group(await album_file_ids(session, album_id), body)


@router.get(
    "/albums/{album_id}/search-lyrics/preview",
    summary="What searching an album's lyrics again would touch",
)
async def preview_album_lyrics(album_id: RowId, session: Session) -> dict[str, Any]:
    if await session.get(Album, album_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
    return await _preview(await album_file_ids(session, album_id))


class LyricSearchRequest(BaseModel):
    ids: list[RowId] = Field(min_length=1, max_length=BATCH_MAX)


@router.post("/files/search-lyrics", summary="Search the lyrics of several files again")
async def search_lyrics_for_files(
    body: LyricSearchRequest, session: Session
) -> dict[str, Any]:
    existen = set(await session.scalars(select(File.id).where(File.id.in_(body.ids))))
    faltan = [file_id for file_id in body.ids if file_id not in existen]
    pedidos = [file_id for file_id in body.ids if file_id in existen]
    resultado = await _search(pedidos, force=True)
    return {**resultado, "unknown_ids": faltan}


class LyricResearchRequest(BaseModel):
    replace_manual: bool = False


@router.post(
    "/files/{file_id}/search-lyric", summary="Search the lyric of one file again"
)
async def search_file_lyric(
    file_id: RowId, session: Session, body: LyricResearchRequest | None = None
) -> dict[str, Any]:
    if await session.get(File, file_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    return await _search(
        [file_id], force=True, replace_manual=bool(body and body.replace_manual)
    )


async def _scan_and_reconcile(folder: str | list[str], what: str) -> dict[str, Any]:
    log.info("Targeted scan requested for %s: %s", what, folder)
    try:
        scan = await p2_escaneo.scan_library(folder)
    except TaskBusy as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    result: dict[str, Any] = {
        "scan": {
            "status": scan.status.value,
            "files_seen": scan.files_seen,
            "files_new": scan.files_new,
            "files_updated": scan.files_updated,
            "message": scan.message,
        }
    }
    if not scan.is_complete:
        result["reconcile"] = None
        return result
    try:
        reconcile = await p3_reconciliacion.reconcile()
    except TaskBusy as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    result["reconcile"] = {
        "status": reconcile.status.value,
        "cataloged": reconcile.cataloged,
        "uncataloged": reconcile.uncataloged,
        "moved": reconcile.moved,
        "message": reconcile.message,
    }
    return result


async def _search(
    file_ids: list[int], *, force: bool = False, replace_manual: bool = False
) -> dict[str, Any]:
    try:
        return await search_files(file_ids, force=force, replace_manual=replace_manual)
    except TaskBusy as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error


RETRY_BATCH_MAX = BATCH_MAX


class RetryRequest(BaseModel):
    file_ids: list[RowId] = Field(min_length=1, max_length=RETRY_BATCH_MAX)


@router.post("/files/retry-unreadable", summary="Try to read unreadable files again")
async def retry_unreadable(body: RetryRequest, session: Session) -> dict[str, Any]:
    carpetas: list[str] = []
    vistas: set[str] = set()
    for item in await session.scalars(
        select(File)
        .where(File.status == FileStatus.READ_ERROR, File.id.in_(body.file_ids))
        .order_by(File.path)
    ):
        carpeta = album_folder_of(item.path)
        clave = carpeta.lower()
        if clave not in vistas:
            vistas.add(clave)
            carpetas.append(carpeta)
    if not carpetas:
        return {"folders": 0, "results": []}
    hecho = await _scan_and_reconcile(carpetas, "retry")
    return {"folders": len(carpetas), "folders_scanned": carpetas, **hecho}


@router.post(
    "/files/{file_id}/rescan", summary="Rescan a file's folder and reconcile it"
)
async def rescan_file(file_id: RowId, session: Session) -> dict[str, Any]:
    item = await session.get(File, file_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    return await _scan_and_reconcile(album_folder_of(item.path), "file")
