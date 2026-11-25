from __future__ import annotations
import asyncio
import re
from dataclasses import dataclass
from typing import Any
import httpx
from app.clients.lidarr import API_PATH, CIRCUIT_NAME
from app.core.circuito import get_circuit
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings
from app.services.imagenes_cache import cache_path, exists, store
from app.services.rutas import PathValidationError

log = get_logger("Artwork")
WANTED_TYPES = ("poster", "cover", "disc")
COVER_PATH = re.compile(
    "^(?P<albums>Albums/)?(?P<id>\\d+)/(?P<name>[A-Za-z0-9_-]+\\.(?:jpg|jpeg|png|webp))$",
    re.IGNORECASE | re.ASCII,
)
_TIMEOUT_S = 10.0


async def cache_images(images: Any, client: httpx.AsyncClient) -> int:
    if not isinstance(images, list):
        return 0
    downloaded = 0
    for image in images:
        if not isinstance(image, dict):
            continue
        if image.get("cover_type") not in WANTED_TYPES:
            continue
        url = image.get("url") or ""
        path, last_write = _split(url)
        if not path:
            continue
        try:
            target = cache_path(path, last_write)
        except PathValidationError:
            continue
        if exists(target):
            continue
        if await _download(client, path, target):
            downloaded += 1
    return downloaded


async def _download(client: httpx.AsyncClient, path: str, target: Any) -> bool:
    traida = await fetch_cover(client, path)
    if traida.content is None:
        return False
    await asyncio.to_thread(store, target, traida.content)
    return True


@dataclass(frozen=True, slots=True)
class FetchedCover:
    content: bytes | None
    unreachable: bool = False


async def fetch_cover(
    client: httpx.AsyncClient, path: str, *, timeout_s: float = _TIMEOUT_S
) -> FetchedCover:
    circuit = get_circuit(CIRCUIT_NAME)
    if not circuit.allow():
        return FetchedCover(None, unreachable=True)
    rutas = _cover_paths(path)
    if rutas is None:
        return FetchedCover(None)
    settings = get_app_settings()
    base = settings.lidarr_url.rstrip("/")
    por_api, por_mediacover = rutas
    traida, reintentar = await _ask(
        client,
        f"{base}{por_api}",
        path,
        timeout_s,
        headers={"X-Api-Key": settings.lidarr_api_key},
    )
    if not reintentar:
        return traida
    traida, _ = await _ask(client, f"{base}{por_mediacover}", path, timeout_s)
    return FetchedCover(None) if traida.unreachable else traida


async def _ask(
    client: httpx.AsyncClient,
    url: str,
    path: str,
    timeout_s: float,
    *,
    headers: dict[str, str] | None = None,
) -> tuple[FetchedCover, bool]:
    circuit = get_circuit(CIRCUIT_NAME)
    tope = get_app_settings().cover_max_size_kb * 1024
    try:
        async with client.stream(
            "GET", url, headers=headers, timeout=timeout_s
        ) as response:
            circuit.record_success()
            tipo = response.headers.get("content-type", "").lower()
            if response.status_code != httpx.codes.OK or not tipo.startswith("image/"):
                return (FetchedCover(None), True)
            partes: list[bytes] = []
            leido = 0
            async for trozo in response.aiter_bytes():
                leido += len(trozo)
                if leido > tope:
                    log.warning(
                        "The cover %s from Lidarr is over the %d KB limit, so it was not kept. Raise Largest cover shown in Settings, Library, Scanning if this is normal.",
                        path,
                        get_app_settings().cover_max_size_kb,
                    )
                    return (FetchedCover(None), False)
                partes.append(trozo)
    except httpx.RequestError as error:
        log.debug("Could not fetch cover %s: %s", path, error)
        circuit.record_failure(f"{type(error).__name__} fetching a cover")
        return (FetchedCover(None, unreachable=True), False)
    return (FetchedCover(b"".join(partes)), False)


def _cover_paths(path: str) -> tuple[str, str] | None:
    encontrada = COVER_PATH.match(path)
    if encontrada is None:
        return None
    albums = bool(encontrada["albums"])
    numero, nombre = (encontrada["id"], encontrada["name"])
    tipo = "album" if albums else "artist"
    return (
        f"{API_PATH}/mediacover/{tipo}/{numero}/{nombre}",
        f"/MediaCover/{('Albums/' if albums else '')}{numero}/{nombre}",
    )


def _split(url: str) -> tuple[str, str | None]:
    if "/MediaCover/" not in url:
        return ("", None)
    path = url.split("/MediaCover/", 1)[1]
    if "?" not in path:
        return (path, None)
    path, query = path.split("?", 1)
    for piece in query.split("&"):
        name, _, value = piece.partition("=")
        if name == "lastWrite":
            return (path, value)
    return (path, None)


__all__ = ["COVER_PATH", "WANTED_TYPES", "FetchedCover", "cache_images", "fetch_cover"]
