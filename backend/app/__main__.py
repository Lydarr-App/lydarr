from __future__ import annotations
import os
import uvicorn
from app.core.registro import configure_logging, get_logger
from app.core.settings_store import (
    _DEFAULTS,
    bind_address_host,
    bind_address_problem,
    host_config,
    load_app_settings_sync,
    load_host_config,
    note_bind_fallback,
    parse_setting,
)
from app.services import reinicio


def donde_escuchar() -> tuple[str, int]:
    load_host_config()
    ajustes = load_app_settings_sync()
    direccion, puerto = (ajustes.bind_address, ajustes.port)
    if host_config() is None:
        crudo = os.environ.get("BIND_ADDRESS")
        if crudo and direccion == _DEFAULTS.bind_address:
            valor, problema = parse_setting("bind_address", crudo)
            if problema is None:
                direccion = valor
            else:
                note_bind_fallback(problema)
        crudo = os.environ.get("PORT")
        if crudo and puerto == _DEFAULTS.port:
            valor, problema = parse_setting("port", crudo)
            puerto = valor if problema is None else puerto
    problema = bind_address_problem(direccion)
    if problema is not None:
        get_logger("Lydarr").error("%s Listening on every interface instead", problema)
        note_bind_fallback(problema)
        direccion = _DEFAULTS.bind_address
    reinicio.running_bind_address = direccion.strip()
    reinicio.running_port = puerto
    return (bind_address_host(direccion), puerto)


def main() -> None:
    configure_logging()
    host, puerto = donde_escuchar()
    get_logger("Lydarr").info("Listening on %s:%d", host, puerto)
    uvicorn.run("app.main:create_app", factory=True, host=host, port=puerto)


if __name__ == "__main__":
    main()
