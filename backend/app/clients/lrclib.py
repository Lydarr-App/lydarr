from __future__ import annotations
import asyncio
import errno
import math
import socket
import time
import unicodedata
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any, Self, TypeVar
from urllib.parse import urlsplit, urlunsplit
import httpx
from app import __version__
from app.clients.salida import outbound_options
from app.core.circuito import CircuitBreaker, get_circuit
from app.core.registro import acotado, get_logger
from app.core.settings_store import (
    LRCLIB_PAUSE_CEILING_S,
    get_app_settings,
    lrclib_servers,
)
from app.core.tasa import SequentialRateLimiter, backoff_delay
from app.db.base import SQLITE_MAX_INT
from app.services.lrc import lyric_problem

SERVICE_NAME = "lrclib"
log = get_logger("LrclibClient")
T = TypeVar("T")
_limiters: dict[str, SequentialRateLimiter] = {}
_pausas: dict[str, float] = {}


class LrclibError(Exception):
    pass


class LrclibUnavailable(LrclibError):
    pass


def why_unreachable(error: httpx.RequestError) -> str:
    if isinstance(error, httpx.ConnectTimeout):
        return "the server did not accept the connection in time; check its address and port, or whether it is running"
    if isinstance(error, httpx.TimeoutException):
        return "LRCLIB did not answer in time; the service may be down, or this machine's connection may be slow"
    causas: list[BaseException] = []
    actual: BaseException | None = error
    while actual is not None and len(causas) < 8:
        causas.append(actual)
        actual = actual.__cause__ or actual.__context__
    texto = " ".join((str(causa) for causa in causas)).lower()
    codigos = {getattr(causa, "errno", None) for causa in causas}
    if any((isinstance(causa, socket.gaierror) for causa in causas)) or any(
        (
            pista in texto
            for pista in (
                "name or service not known",
                "temporary failure in name resolution",
                "nodename nor servname",
                "getaddrinfo failed",
            )
        )
    ):
        return "the LRCLIB server's name does not resolve, which usually means this machine has no internet connection or its DNS is failing"
    if (
        codigos & {errno.ENETUNREACH, errno.EHOSTUNREACH}
        or "network is unreachable" in texto
    ):
        return "this machine has no route to the internet"
    if errno.ECONNREFUSED in codigos or "connection refused" in texto:
        return "LRCLIB refused the connection, so the service is probably down"
    return f"the connection failed ({type(error).__name__})"


def _timeouts(respuesta_s: float, conexion_s: float) -> httpx.Timeout:
    return httpx.Timeout(respuesta_s, connect=min(conexion_s, respuesta_s))


def _server_failing(status_code: int) -> str:
    return f"LRCLIB is up but answering with errors (HTTP {status_code}), so the problem is on their side"


class LrclibRateLimited(LrclibError):
    def __init__(self, message: str, wait_s: float | None = None) -> None:
        super().__init__(message)
        self.wait_s = wait_s


def server_label(url: str) -> str:
    return urlsplit(url).netloc.rpartition("@")[2] or url


def public_url(url: str) -> str:
    partes = urlsplit(url)
    host = partes.netloc.rpartition("@")[2]
    return urlunsplit((partes.scheme, host, partes.path.rstrip("/"), "", ""))


def circuit_name(url: str) -> str:
    ruta = urlsplit(url).path.rstrip("/")
    return f"LRCLIB {server_label(url)}{ruta}"


@dataclass(frozen=True, slots=True)
class LrclibLyrics:
    id: int
    track_name: str
    artist_name: str
    album_name: str | None
    duration_s: float | None
    instrumental: bool
    plain_lyrics: str | None
    synced_lyrics: str | None


class LrclibClient:
    def __init__(
        self,
        *,
        base_url: str | None = None,
        timeout: float | None = None,
        retries: int | None = None,
        retry_backoff_s: float | None = None,
        request_delay_s: float | None = None,
        circuit: CircuitBreaker | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        settings = get_app_settings()
        self._retries = settings.lrclib_retries if retries is None else retries
        self._backoff = (
            settings.lrclib_retry_backoff_s
            if retry_backoff_s is None
            else retry_backoff_s
        )
        base = (base_url or lrclib_servers(settings)[0]).rstrip("/")
        self.label = server_label(base)
        self.public_url = public_url(base)
        self.circuit = circuit or get_circuit(circuit_name(base))
        self._limiter = _get_limiter(
            self.public_url,
            settings.lrclib_request_delay_ms / 1000
            if request_delay_s is None
            else request_delay_s,
        )
        self._client = httpx.AsyncClient(
            base_url=base,
            headers={"User-Agent": build_user_agent()},
            timeout=_timeouts(
                settings.lrclib_timeout_s if timeout is None else timeout,
                settings.lrclib_connect_timeout_s,
            ),
            **outbound_options(transport),
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_exc_info: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    def paused_for(self) -> float:
        hasta = _pausas.get(self.public_url)
        if hasta is None:
            return 0.0
        resta = hasta - time.monotonic()
        if resta <= 0:
            _pausas.pop(self.public_url, None)
            return 0.0
        return resta

    async def get(
        self,
        artist_name: str,
        track_name: str,
        *,
        album_name: str | None = None,
        duration_s: float | None = None,
    ) -> LrclibLyrics | None:
        params: dict[str, Any] = {"artist_name": artist_name, "track_name": track_name}
        if album_name:
            params["album_name"] = album_name
        if duration_s is not None:
            params["duration"] = int(round(duration_s))
        payload = await self._request("/api/get", params=params)
        return _parse(payload) if isinstance(payload, dict) else None

    async def get_by_id(self, lrclib_id: int) -> LrclibLyrics | None:
        payload = await self._request(f"/api/get/{lrclib_id}")
        return _parse(payload) if isinstance(payload, dict) else None

    async def search(
        self,
        *,
        query: str | None = None,
        track_name: str | None = None,
        artist_name: str | None = None,
        album_name: str | None = None,
    ) -> list[LrclibLyrics]:
        params: dict[str, Any] = {}
        if query:
            params["q"] = query
        if track_name:
            params["track_name"] = track_name
        if artist_name:
            params["artist_name"] = artist_name
        if album_name:
            params["album_name"] = album_name
        payload = await self._request("/api/search", params=params)
        if not isinstance(payload, list):
            return []
        entradas = (_parse(item) for item in payload if isinstance(item, dict))
        return [entrada for entrada in entradas if entrada is not None]

    async def _request(self, path: str, *, params: dict[str, Any] | None = None) -> Any:
        pausa = self.paused_for()
        if pausa > 0:
            tope = get_app_settings().lrclib_max_retry_after_s
            raise LrclibRateLimited(
                f"{self.label} asked Lydarr to slow down: paused {pausa:.0f} s more",
                wait_s=pausa if pausa <= tope else None,
            )
        if not self.circuit.allow():
            log.debug("Query skipped, circuit open: %s %s", path, _describe(params))
            raise LrclibUnavailable(
                f"{self.label} cannot be reached: {self.circuit.last_failure or 'it failed recently'}. Next try in {self.circuit.seconds_until_probe:.0f} s"
            )
        last_error: str | None = None
        for attempt in range(self._retries + 1):
            try:
                async with self._limiter.slot():
                    response = await self._client.get(path, params=params)
            except httpx.RequestError as error:
                log.error(
                    "GET %s%s %s failed - %s: %s",
                    self.label,
                    path,
                    _describe(params),
                    type(error).__name__,
                    error,
                )
                last_error = why_unreachable(error)
                self.circuit.record_failure(last_error)
            else:
                log.info(
                    "GET %s%s %s -> %d",
                    self.label,
                    path,
                    _describe(params),
                    response.status_code,
                )
                outcome = await self._handle(response)
                if outcome is not _RETRY:
                    return outcome
                last_error = (
                    _server_failing(response.status_code)
                    if response.status_code >= httpx.codes.INTERNAL_SERVER_ERROR
                    else f"HTTP {response.status_code}"
                )
            if attempt < self._retries and self._backoff > 0:
                delay = backoff_delay(self._backoff, attempt)
                log.debug("Retry %d of %d in %.1f s", attempt + 1, self._retries, delay)
                await asyncio.sleep(delay)
        intentos = self._retries + 1
        raise LrclibUnavailable(
            f"{self.label} could not be reached after {intentos} {('attempt' if intentos == 1 else 'attempts')}: {last_error}"
        )

    async def _handle(self, response: httpx.Response) -> Any:
        if response.status_code == httpx.codes.NOT_FOUND:
            self.circuit.record_success()
            return None
        if response.status_code == httpx.codes.TOO_MANY_REQUESTS:
            self.circuit.record_rate_limited()
            self._pause(response)
        if response.status_code >= httpx.codes.INTERNAL_SERVER_ERROR:
            self.circuit.record_failure(_server_failing(response.status_code))
            return _RETRY
        if response.is_error:
            self.circuit.record_success()
            raise LrclibError(f"{self.label} responded {response.status_code}")
        self.circuit.record_success()
        try:
            return response.json()
        except ValueError as error:
            raise LrclibError(
                f"{self.label} returned something that is not JSON"
            ) from error

    def _pause(self, response: httpx.Response) -> None:
        settings = get_app_settings()
        wait = _parse_retry_after(response.headers.get("Retry-After"))
        if wait is None:
            wait = self._backoff
        log.warning(
            "HTTP 429 from %s, honouring Retry-After: %.0f s (rate limiting, the circuit stays closed)",
            self.label,
            wait,
        )
        _pausas[self.public_url] = time.monotonic() + min(
            max(wait, 0.0), LRCLIB_PAUSE_CEILING_S
        )
        if wait > settings.lrclib_max_retry_after_s:
            raise LrclibRateLimited(
                f"{self.label} asked to wait {wait:.0f} s, above the {settings.lrclib_max_retry_after_s:.0f} s cap"
            )
        raise LrclibRateLimited(
            f"{self.label} asked Lydarr to slow down for {wait:.0f} s", wait_s=wait
        )


class LrclibServers:
    def __init__(
        self,
        clients: Sequence[LrclibClient] | None = None,
        *,
        factory: Callable[..., LrclibClient] | None = None,
    ) -> None:
        if clients is None:
            crear = factory or LrclibClient
            clients = [crear(base_url=url) for url in lrclib_servers()]
        self.clients = list(clients)
        self.answered_by: LrclibClient | None = None

    @classmethod
    def of(cls, cliente: LrclibClient | LrclibServers) -> LrclibServers:
        return cliente if isinstance(cliente, LrclibServers) else cls([cliente])

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_exc_info: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        for cliente in self.clients:
            await cliente.aclose()

    async def first(
        self, consulta: Callable[[LrclibClient], Awaitable[T | None]]
    ) -> T | None:
        caidos: list[tuple[LrclibClient, LrclibError]] = []
        respondio = False
        for cliente in self.clients:
            try:
                respuesta = await consulta(cliente)
            except (LrclibUnavailable, LrclibRateLimited) as error:
                caidos.append((cliente, error))
                continue
            respondio = True
            if respuesta:
                self.answered_by = cliente
                return respuesta
        if not respondio:
            raise LrclibUnavailable(self.none_answered(caidos))
        return None

    async def every(
        self, consulta: Callable[[LrclibClient], Awaitable[list[T]]]
    ) -> list[T]:
        caidos: list[tuple[LrclibClient, LrclibError]] = []
        juntos: list[T] = []
        respondio = False
        for cliente in self.clients:
            try:
                juntos.extend(await consulta(cliente))
            except (LrclibUnavailable, LrclibRateLimited) as error:
                caidos.append((cliente, error))
                continue
            respondio = True
        if not respondio:
            raise LrclibUnavailable(self.none_answered(caidos))
        return juntos

    def none_answered(self, caidos: Sequence[tuple[LrclibClient, LrclibError]]) -> str:
        partes = [
            f"{self.clients.index(cliente) + 1} {cliente.label} ({error})"
            for cliente, error in caidos
        ]
        return "LRCLIB not answering: " + ", ".join(partes)


_RETRY = object()


def entry_url(lrclib_id: int, server: str | None = None) -> str:
    base = public_url(server or lrclib_servers()[0])
    return f"{base}/api/get/{lrclib_id}"


def build_user_agent() -> str:
    import app

    pagina = app.__homepage__.strip()
    contacto = app.__contact__.strip()
    if not pagina or not contacto:
        raise RuntimeError(
            "app.__homepage__ or app.__contact__ is empty: the User-Agent needs both"
        )
    return f"Lydarr/{__version__} ({pagina}; {contacto})"


def _describe(params: dict[str, Any] | None) -> str:
    if not params:
        return ""
    return " ".join((f'{key}="{acotado(str(valor))}"' for key, valor in params.items()))


def _get_limiter(servidor: str, min_interval_s: float) -> SequentialRateLimiter:
    limitador = _limiters.get(servidor)
    if limitador is None or limitador.min_interval_s != min_interval_s:
        limitador = _limiters[servidor] = SequentialRateLimiter(min_interval_s)
    return limitador


def reset_limiter() -> None:
    _limiters.clear()
    _pausas.clear()


def _parse(payload: dict[str, Any]) -> LrclibLyrics | None:
    lrclib_id = _id_guardable(payload.get("id"))
    if lrclib_id is None:
        log.warning(
            "Discarding an LRCLIB entry: its id is not a usable number (%s)",
            acotado(repr(payload.get("id"))),
        )
        return None
    nombres: dict[str, str | None] = {}
    for clave in ("trackName", "artistName", "albumName"):
        valor = payload.get(clave)
        problema = _problema_de_nombre(valor)
        if problema is not None:
            log.warning(
                "Discarding LRCLIB entry %s: its %s %s", lrclib_id, clave, problema
            )
            return None
        nombres[clave] = valor or None
    return LrclibLyrics(
        id=lrclib_id,
        track_name=nombres["trackName"] or "",
        artist_name=nombres["artistName"] or "",
        album_name=nombres["albumName"],
        duration_s=_as_float(payload.get("duration")),
        instrumental=bool(payload.get("instrumental", False)),
        plain_lyrics=_dentro_de_limite(
            payload.get("plainLyrics") or None, lrclib_id, "plain"
        ),
        synced_lyrics=_dentro_de_limite(
            payload.get("syncedLyrics") or None, lrclib_id, "synced"
        ),
    )


def _id_guardable(valor: object) -> int | None:
    if isinstance(valor, bool) or not isinstance(valor, int):
        return None
    return valor if 1 <= valor <= SQLITE_MAX_INT else None


def _problema_de_nombre(valor: object) -> str | None:
    if valor is None:
        return None
    if not isinstance(valor, str):
        return "is not text"
    tope = get_app_settings().lrclib_name_max_chars
    if len(valor) > tope:
        return f"is {len(valor)} characters long, over the {tope} character limit"
    for caracter in valor:
        if unicodedata.category(caracter) in ("Cc", "Cs"):
            return f"contains a control character (U+{ord(caracter):04X})"
    return None


def _dentro_de_limite(texto: str | None, lrclib_id: object, cual: str) -> str | None:
    problema = lyric_problem(texto)
    if problema is None:
        return texto
    log.warning(
        "Discarding the %s lyric of LRCLIB entry %s: it %s", cual, lrclib_id, problema
    )
    return None


def _parse_retry_after(raw: str | None) -> float | None:
    if not raw:
        return None
    try:
        segundos = float(raw.strip())
    except ValueError:
        return None
    return max(0.0, segundos) if math.isfinite(segundos) else None


def _as_float(value: object) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None
