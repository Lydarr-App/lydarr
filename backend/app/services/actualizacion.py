from __future__ import annotations
import math
import re
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit
import httpx
from app import __version__
from app.clients.salida import outbound_options
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings

log = get_logger("Updates")
_TIMEOUT_S = 15.0
_TOPE_LIMITE_S = 3600.0
_VERSION = re.compile("[vV]?\\d{1,4}\\.\\d{1,4}\\.\\d{1,4}(?:-[0-9A-Za-z.]{1,20})?")
_FECHA_MAX = 40


@dataclass(frozen=True, slots=True)
class Release:
    version: str
    published_at: str | None
    url: str | None
    notes: str | None

    @property
    def is_newer(self) -> bool:
        return _compare(self.version, __version__) > 0


@dataclass(frozen=True, slots=True)
class CheckFailure:
    at: datetime
    reason: str


_latest: Release | None = None
_failure: CheckFailure | None = None
_no_antes_de: float | None = None


def current_release() -> Release | None:
    return _latest


def last_failure() -> CheckFailure | None:
    return _failure


def _fallo(reason: str) -> None:
    global _failure
    from app.db.base import utcnow

    _failure = CheckFailure(at=utcnow(), reason=reason)


def seconds_until_next_check() -> float | None:
    if not asked_recently():
        return None
    assert _no_antes_de is not None
    return max(0.0, _no_antes_de - time.monotonic())


def asked_recently() -> bool:
    return _no_antes_de is not None and time.monotonic() < _no_antes_de


def _espera_del_limite(response: httpx.Response) -> float:
    piso = float(get_app_settings().update_check_min_interval_s)
    pedido = piso
    try:
        if "retry-after" in response.headers:
            pedido = float(response.headers["retry-after"])
        elif "x-ratelimit-reset" in response.headers:
            pedido = float(response.headers["x-ratelimit-reset"]) - time.time()
    except ValueError:
        pedido = piso
    if math.isnan(pedido):
        pedido = piso
    return min(max(pedido, piso), _TOPE_LIMITE_S)


async def check_for_update() -> Release | None:
    global _latest, _failure, _no_antes_de
    settings = get_app_settings()
    if not settings.update_check_url.strip():
        _failure = None
        return None
    if asked_recently():
        log.debug("Asked for the latest release a moment ago; not asking again yet")
        return _latest
    _no_antes_de = time.monotonic() + settings.update_check_min_interval_s
    try:
        async with httpx.AsyncClient(
            timeout=_TIMEOUT_S, **outbound_options()
        ) as client:
            response = await client.get(
                settings.update_check_url.strip(),
                headers={"Accept": "application/vnd.github+json"},
            )
        if response.status_code in (
            httpx.codes.FORBIDDEN,
            httpx.codes.TOO_MANY_REQUESTS,
        ):
            espera = _espera_del_limite(response)
            _no_antes_de = time.monotonic() + espera
            log.debug("Update check was limited; not asking for %.0f s", espera)
            _fallo(
                f"the release service answered {response.status_code}; not asking again for {round(espera / 60) or 1} min"
            )
            return None
        if response.status_code != httpx.codes.OK:
            log.debug("Update check returned %d", response.status_code)
            _fallo(f"the release service answered {response.status_code}")
            return None
        payload = response.json()
    except httpx.RequestError as error:
        log.debug("Could not check for updates: %s", error)
        _fallo("the release service did not answer")
        return None
    except ValueError as error:
        log.debug("Could not check for updates: %s", error)
        _fallo("the release service did not answer with a release")
        return None
    release = _parse(payload)
    if release is None:
        _fallo("the release service did not answer with a release")
        return None
    _failure = None
    _latest = release
    if release.is_newer:
        log.info("Version %s is available, this is %s", release.version, __version__)
    return release


def _parse(payload: Any) -> Release | None:
    if not isinstance(payload, dict):
        return None
    tag = payload.get("tag_name")
    if not isinstance(tag, str) or not _VERSION.fullmatch(tag.strip()):
        return None
    return Release(
        version=tag.strip().lstrip("vV"),
        published_at=_fecha(payload.get("published_at")),
        url=_enlace_web(payload.get("html_url")),
        notes=payload.get("body"),
    )


def _fecha(valor: Any) -> str | None:
    if not isinstance(valor, str) or len(valor) > _FECHA_MAX:
        return None
    try:
        datetime.fromisoformat(valor)
    except ValueError:
        return None
    return valor


def _enlace_web(valor: Any) -> str | None:
    if not isinstance(valor, str):
        return None
    enlace = valor.strip()
    partes = urlsplit(enlace)
    return enlace if partes.scheme in ("http", "https") and partes.netloc else None


def _compare(left: str, right: str) -> int:
    a = _clave(left)
    b = _clave(right)
    return (a > b) - (a < b)


def _clave(version: str) -> tuple[tuple[int, ...], tuple[Any, ...]]:
    nucleo, _, previa = version.partition("-")
    numbers = [int(item) for item in re.findall("\\d+", nucleo)[:3]]
    partes = tuple(numbers + [0] * (3 - len(numbers)))
    if not previa:
        return (partes, (1,))
    identificadores = tuple(
        (
            (0, int(item), "") if item.isdigit() else (1, 0, item)
            for item in previa.split(".")
        )
    )
    return (partes, (0, identificadores))
