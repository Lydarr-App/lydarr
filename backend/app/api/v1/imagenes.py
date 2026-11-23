from __future__ import annotations
import asyncio
from pathlib import Path
import httpx
from fastapi import APIRouter, HTTPException, Response, status
from app.api.deps import Session
from app.clients.salida import outbound_options
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings
from app.db.base import RowId
from app.db.models import File
from app.services.audio import extract_cover
from app.services.caratulas import COVER_PATH, fetch_cover
from app.services.imagenes_cache import cache_path, read, read_any_version, store
from app.services.rutas import PathValidationError, validate_within_root

router = APIRouter(prefix="/images", tags=["images"])
log = get_logger("Images")
_CACHE_SECONDS = 604800
_TIMEOUT_S = 4.0
_MEDIA_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}


@router.get("/embedded/{file_id}", summary="Cover art embedded in a file")
async def embedded_cover(file_id: RowId, session: Session) -> Response:
    item = await session.get(File, file_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown file")
    try:
        validate_within_root(item.path)
    except PathValidationError as error:
        log.error("Rejected a cover outside the library: %s", error)
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown file") from error
    destino = cache_path(f"embedded/{file_id}.jpg", str(item.mtime or 0))
    guardada = await asyncio.to_thread(read, destino)
    if guardada is not None:
        return _served(guardada, "cover.jpg")
    datos = await asyncio.to_thread(extract_cover, item.path)
    if datos is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "That file has no embedded cover"
        )
    await asyncio.to_thread(store, destino, datos)
    return _served(datos, "cover.jpg")


@router.get("/{path:path}", summary="Cover art, from the local copy or Lidarr")
async def media_cover(path: str, lastWrite: str | None = None) -> Response:
    if not COVER_PATH.match(path):
        log.warning("Rejected image path: %r", path)
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown image")
    try:
        cached = cache_path(path, lastWrite)
    except PathValidationError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown image") from None
    stored = await asyncio.to_thread(read, cached)
    if stored is not None:
        return _served(stored, path)
    base = get_app_settings().lidarr_url.rstrip("/")
    if not base:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Lydarr has no Lidarr connection configured yet.",
        )
    async with httpx.AsyncClient(**outbound_options()) as client:
        traida = await fetch_cover(client, path, timeout_s=_TIMEOUT_S)
    if traida.unreachable:
        return await _stale_or_unavailable(path)
    if traida.content is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown image")
    await asyncio.to_thread(store, cached, traida.content)
    return _served(traida.content, path)


def _served(content: bytes, path: str, *, stale: bool = False) -> Response:
    cache = "no-cache" if stale else f"public, max-age={_CACHE_SECONDS}, immutable"
    return Response(
        content=content,
        media_type=_MEDIA_TYPES.get(Path(path).suffix.lower(), "image/jpeg"),
        headers={"Cache-Control": cache},
    )


async def _stale_or_unavailable(path: str) -> Response:
    stale = await asyncio.to_thread(read_any_version, path)
    if stale is not None:
        return _served(stale, path, stale=True)
    raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Lidarr is not responding")
