from __future__ import annotations
import asyncio
import os
import signal
from pathlib import Path
from app.core.registro import get_logger
from app.services import presencia

log = get_logger("Lydarr")
_S6 = (Path("/run/s6/basedir"), Path("/run/s6-rc"))
_ESPERA_S = 0.5
_CONTENEDOR = (Path("/.dockerenv"), Path("/run/.containerenv"))
running_url_base: str = ""
running_bind_address: str | None = None
running_port: int | None = None


def _marca(ruta: Path) -> bool:
    return presencia.presence(ruta) is not presencia.Presence.ABSENT


def in_container() -> bool:
    return supervisor() == "s6" or any((_marca(ruta) for ruta in _CONTENEDOR))


def anotar_donde_escucha() -> None:
    from app.core.config import get_settings

    ruta = get_settings().listen_file
    if ruta is None or running_port is None or running_bind_address is None:
        return
    temporal = ruta.with_name(f".{ruta.name}.tmp")
    try:
        temporal.write_text(
            f"{running_bind_address}\n{running_port}\n{running_url_base}\n"
        )
        os.replace(temporal, ruta)
    except OSError as error:
        log.warning("Could not write %s for the healthcheck: %s", ruta, error)


def running_values(request_port: int | None) -> dict[str, object]:
    return {
        "port": running_port if running_port is not None else request_port,
        "bind_address": running_bind_address,
        "url_base": running_url_base,
    }


def pending_restart(request_port: int | None) -> dict[str, dict[str, object]]:
    from app.core.settings_store import (
        bind_address_at_startup,
        get_app_settings,
        mounted_url_base,
    )

    ajustes = get_app_settings()
    corriendo = running_values(request_port)
    guardado = mounted_url_base(ajustes.url_base)
    pendiente: dict[str, dict[str, object]] = {}
    if corriendo["port"] is not None and ajustes.port != corriendo["port"]:
        pendiente["port"] = {"running": corriendo["port"], "saved": ajustes.port}
    if corriendo["bind_address"] is not None:
        al_arrancar, _ = bind_address_at_startup(ajustes.bind_address)
        if al_arrancar != corriendo["bind_address"]:
            pendiente["bind_address"] = {
                "running": corriendo["bind_address"],
                "saved": al_arrancar,
            }
    if guardado != running_url_base:
        pendiente["url_base"] = {"running": running_url_base, "saved": guardado}
    return pendiente


def supervisor() -> str | None:
    if os.environ.get("INVOCATION_ID"):
        return "systemd"
    if any(
        (
            presencia.presence(ruta)
            not in (presencia.Presence.ABSENT, presencia.Presence.UNKNOWN)
            for ruta in _S6
        )
    ):
        return "s6"
    return None


_PEDIDO = False


def restart_requested() -> bool:
    return _PEDIDO


def restart_soon() -> bool:
    global _PEDIDO
    if _PEDIDO:
        return False
    log.warning(
        "Restart requested from the interface; %s will start Lydarr again", supervisor()
    )
    asyncio.get_running_loop().call_later(
        _ESPERA_S, os.kill, os.getpid(), signal.SIGTERM
    )
    _PEDIDO = True
    return True
