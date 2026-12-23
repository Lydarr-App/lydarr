from __future__ import annotations
import asyncio
import re
from dataclasses import dataclass
from typing import Any
import httpx
from app.clients.lidarr import API_PATH, CIRCUIT_NAME
from app.clients.lrclib import build_user_agent
from app.core.circuito import get_circuit
from app.core.registro import acotado, get_logger
from app.core.settings_store import get_app_settings
from app.services.imagenes_cache import cache_path, exists, store
from app.services.rutas import PathValidationError

log = get_logger("Artwork")
WANTED_TYPES = ("poster", "cover", "disc")
_RESERVA_DE = {"disc": "cover"}
COVER_PATH = re.compile(
    "^(?P<albums>Albums/)?(?P<id>\\d+)/(?P<name>[A-Za-z0-9_-]+\\.(?:jpg|jpeg|png|webp))$",
    re.IGNORECASE | re.ASCII,
)
REMOTE_COVER_HOST = "images.lidarr.audio"
_TIMEOUT_S = 10.0


async def cache_images(images: Any, client: httpx.AsyncClient) -> int:
    if not isinstance(images, list):
        return 0
    validas = [
        i for i in images if isinstance(i, dict) and i.get("cover_type") in WANTED_TYPES
    ]
    validas.sort(key=lambda i: i.get("cover_type") in _RESERVA_DE)
    presentes: set[tuple[str, str]] = set()
    downloaded = 0
    for image in validas:
        tipo = image.get("cover_type")
        url = image.get("url") or ""
        path, last_write = _split(url)
        if not path:
            continue
        try:
            target = cache_path(path, last_write)
        except PathValidationError:
            continue
        carpeta = path.rsplit("/", 1)[0]
        if exists(target):
            presentes.add((carpeta, tipo))
            continue
        principal = _RESERVA_DE.get(tipo)
        if await _download(
            client, path, target, image, original=(carpeta, principal) not in presentes
        ):
            presentes.add((carpeta, tipo))
            downloaded += 1
    return downloaded


async def _download(
    client: httpx.AsyncClient,
    path: str,
    target: Any,
    image: dict[str, Any],
    *,
    original: bool = True,
) -> bool:
    remote_url = image.get("remote_url") if original else None
    label = image.get("label")
    traida = await fetch_cover(
        client,
        path,
        remote_url=remote_url if isinstance(remote_url, str) else None,
        label=label if isinstance(label, str) else None,
    )
    if traida.content is None:
        return False
    await asyncio.to_thread(store, target, traida.content)
    return True


@dataclass(frozen=True, slots=True)
class FetchedCover:
    content: bytes | None
    unreachable: bool = False


async def fetch_cover(
    client: httpx.AsyncClient,
    path: str,
    *,
    remote_url: str | None = None,
    label: str | None = None,
    timeout_s: float = _TIMEOUT_S,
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
    traida, reintentar = await _ask(client, f"{base}{por_mediacover}", path, timeout_s)
    if traida.unreachable:
        return FetchedCover(None)
    original = _remote_cover_url(remote_url)
    if not reintentar or original is None:
        return traida
    try:
        agente = build_user_agent()
    except RuntimeError:
        return traida
    traida, _ = await _ask(
        client,
        original,
        path,
        timeout_s,
        headers={"User-Agent": agente},
        label=label,
        lidarr=False,
    )
    return FetchedCover(traida.content)


async def _ask(
    client: httpx.AsyncClient,
    url: str | httpx.URL,
    path: str,
    timeout_s: float,
    *,
    headers: dict[str, str] | None = None,
    label: str | None = None,
    lidarr: bool = True,
) -> tuple[FetchedCover, bool]:
    circuit = get_circuit(CIRCUIT_NAME) if lidarr else None
    origen = "Lidarr" if lidarr else REMOTE_COVER_HOST
    quien = acotado(f"{label} ({path})" if label else path)
    tope = get_app_settings().cover_max_size_kb * 1024
    try:
        async with client.stream(
            "GET", url, headers=headers, timeout=timeout_s
        ) as response:
            if circuit is not None:
                circuit.record_success()
            tipo = response.headers.get("content-type", "").lower()
            if response.status_code != httpx.codes.OK or not tipo.startswith("image/"):
                if not lidarr:
                    log.warning(
                        "Could not fetch the cover of %s from %s: it answered %d %s, not an image",
                        quien,
                        origen,
                        response.status_code,
                        acotado(tipo) or "with no content type",
                    )
                return (FetchedCover(None), True)
            partes: list[bytes] = []
            leido = 0
            async for trozo in response.aiter_bytes():
                leido += len(trozo)
                if leido > tope:
                    log.warning(
                        "The cover of %s from %s is over the %d KB limit, so it was not kept. Raise Largest cover shown in Settings, Library, Scanning if this is normal.",
                        quien,
                        origen,
                        get_app_settings().cover_max_size_kb,
                    )
                    return (FetchedCover(None), False)
                partes.append(trozo)
    except httpx.RequestError as error:
        (log.debug if lidarr else log.warning)(
            "Could not fetch the cover of %s from %s: %s", quien, origen, error
        )
        if circuit is not None:
            circuit.record_failure(f"{type(error).__name__} fetching a cover")
        return (FetchedCover(None, unreachable=True), False)
    if not lidarr:
        log.info(
            "Fetched the cover of %s from %s, as Lidarr would not serve it",
            quien,
            origen,
        )
    return (FetchedCover(b"".join(partes)), False)


def _remote_cover_url(url: str | None) -> httpx.URL | None:
    if not url:
        return None
    try:
        original = httpx.URL(url)
    except httpx.InvalidURL:
        return None
    if original.scheme != "https" or original.userinfo:
        return None
    if original.host != REMOTE_COVER_HOST or original.port is not None:
        return None
    return original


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


__all__ = [
    "COVER_PATH",
    "REMOTE_COVER_HOST",
    "FetchedCover",
    "cache_images",
    "fetch_cover",
]
