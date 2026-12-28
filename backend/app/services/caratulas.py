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
REMOTE_COVER_PREFIX = "https://images.lidarr.audio/cache/"
REMOTE_COVER_HOSTS = frozenset({"assets.fanart.tv", "coverartarchive.org"})
_REDIRECTS = {
    "coverartarchive.org": re.compile(
        "(?:archive\\.org|(?:dn|ia)\\d{1,8}\\.(?:ca|us)\\.archive\\.org)", re.ASCII
    )
}
_MAX_REDIRECTS = 3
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
    url = httpx.URL(url)
    origen = "Lidarr" if lidarr else url.host
    quien = acotado(f"{label} ({path})" if label else path)
    try:
        for _ in range(_MAX_REDIRECTS + 1):
            async with client.stream(
                "GET", url, headers=headers, timeout=timeout_s, follow_redirects=False
            ) as response:
                if circuit is not None:
                    circuit.record_success()
                if lidarr or not response.is_redirect:
                    return await _read(response, quien, origen, lidarr=lidarr)
                destino = _next_hop(origen, url, response.headers["location"])
            if destino is None:
                log.warning(
                    "Could not fetch the cover of %s from %s: it redirected outside its own servers",
                    quien,
                    origen,
                )
                return (FetchedCover(None), True)
            url = destino
        log.warning(
            "Could not fetch the cover of %s from %s: more than %d redirects",
            quien,
            origen,
            _MAX_REDIRECTS,
        )
        return (FetchedCover(None), True)
    except UnicodeError:
        if not lidarr:
            log.warning(
                "Could not fetch the cover of %s from %s: it redirected to a malformed address",
                quien,
                origen,
            )
        return (FetchedCover(None), True)
    except httpx.RequestError as error:
        (log.debug if lidarr else log.warning)(
            "Could not fetch the cover of %s from %s: %s",
            quien,
            origen,
            acotado(str(error)),
        )
        if circuit is not None:
            circuit.record_failure(f"{type(error).__name__} fetching a cover")
        return (FetchedCover(None, unreachable=True), False)


async def _read(
    response: httpx.Response, quien: str, origen: str, *, lidarr: bool
) -> tuple[FetchedCover, bool]:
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
    tope_kb = get_app_settings().cover_max_size_kb
    partes: list[bytes] = []
    leido = 0
    async for trozo in response.aiter_bytes():
        leido += len(trozo)
        if leido > tope_kb * 1024:
            log.warning(
                "The cover of %s from %s is over the %d KB limit, so it was not kept. Raise Largest cover shown in Settings, Library, Scanning if this is normal.",
                quien,
                origen,
                tope_kb,
            )
            return (FetchedCover(None), False)
        partes.append(trozo)
    if not lidarr:
        log.info(
            "Fetched the cover of %s from %s, as Lidarr would not serve it",
            quien,
            origen,
        )
    return (FetchedCover(b"".join(partes)), False)


def _remote_cover_url(url: str | None) -> httpx.URL | None:
    if not url or not url.startswith(REMOTE_COVER_PREFIX):
        return None
    original = _safe_url(url[len(REMOTE_COVER_PREFIX) :])
    if original is None or original.host not in REMOTE_COVER_HOSTS:
        return None
    return original


def _safe_url(url: str) -> httpx.URL | None:
    if _raw_authority_unsafe(url):
        return None
    try:
        parsed = httpx.URL(url)
        parsed.host
    except (httpx.InvalidURL, UnicodeError):
        return None
    if parsed.scheme != "https" or parsed.userinfo:
        return None
    return parsed


def _raw_authority_unsafe(url: str) -> bool:
    _, separador, resto = url.partition("//")
    if not separador:
        return False
    return ":" in re.split("[/?#]", resto, maxsplit=1)[0]


def _next_hop(origen: str, actual: httpx.URL, location: str) -> httpx.URL | None:
    permitidos = _REDIRECTS.get(origen)
    if permitidos is None or _raw_authority_unsafe(location):
        return None
    try:
        destino = _safe_url(str(actual.join(location)))
    except (httpx.InvalidURL, UnicodeError):
        return None
    if destino is None or not permitidos.fullmatch(destino.host):
        return None
    return destino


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
    "REMOTE_COVER_HOSTS",
    "REMOTE_COVER_PREFIX",
    "FetchedCover",
    "cache_images",
    "fetch_cover",
]
