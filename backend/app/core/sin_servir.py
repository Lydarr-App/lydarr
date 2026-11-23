from __future__ import annotations
import html
import json
from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send
from app.core.config import get_settings
from app.core.config_xml import FILE_NAME, read_config_xml
from app.core.red import is_local
from app.db.migraciones import Unavailable

_SOLO_LA_MAQUINA = ("127.0.0.0/8",)
_actual: Unavailable | None = None
_redes: tuple[str, ...] = _SOLO_LA_MAQUINA


def activate(motivo: Unavailable) -> None:
    global _actual, _redes
    hc = read_config_xml(get_settings().config_dir / FILE_NAME)
    if hc is None or hc.closed:
        _redes = _SOLO_LA_MAQUINA
    else:
        _redes = tuple(hc.values.get("local_networks", ()))
    _actual = motivo


def deactivate() -> None:
    global _actual, _redes
    _actual = None
    _redes = _SOLO_LA_MAQUINA


def current() -> Unavailable | None:
    return _actual


def _pagina(texto: str) -> bytes:
    return f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>Lydarr is not serving</title>\n<style>\nbody{{font-family:system-ui,sans-serif;max-width:40rem;margin:4rem auto;padding:0 1rem;\ncolor:#1f2328;background:#fff}}\n@media (prefers-color-scheme:dark){{body{{color:#e6edf3;background:#0d1117}}}}\np{{line-height:1.5;white-space:pre-wrap}}\n</style></head>\n<body><h1>Lydarr is not serving</h1><p>{html.escape(texto)}</p></body></html>\n'.encode()


class UnavailableMiddleware:
    def __init__(self, app: ASGIApp, base: str = "") -> None:
        self.app = app
        self.base = base

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        motivo = _actual
        if motivo is None or scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        texto = motivo.detail if is_local(Request(scope), _redes) else motivo.public
        ruta: str = scope["path"]
        if ruta == f"{self.base}/ping":
            cuerpo = json.dumps({"status": "Unavailable"}).encode()
            tipo = b"application/json"
        elif ruta.startswith(f"{self.base}/api"):
            cuerpo = json.dumps({"detail": texto}).encode()
            tipo = b"application/json"
        else:
            cuerpo = _pagina(texto)
            tipo = b"text/html; charset=utf-8"
        await send(
            {
                "type": "http.response.start",
                "status": 503,
                "headers": [
                    (b"content-type", tipo),
                    (b"content-length", str(len(cuerpo)).encode()),
                    (b"retry-after", b"60"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": cuerpo})
