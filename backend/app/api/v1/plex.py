from __future__ import annotations
from typing import Any
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from app.api.deps import Session
from app.clients.plex import CIRCUIT_NAME, PlexClient, PlexError, PlexUnavailable
from app.core.circuito import CircuitBreaker
from app.core.red import loopback_hint, public_url
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings, setting_problem
from app.services import avisos_plex, credenciales

router = APIRouter(tags=["plex"])
log = get_logger("PlexClient")


@router.get("/plex", summary="The Plex connection and what is waiting to be told")
async def plex_status(session: Session) -> dict[str, Any]:
    return await avisos_plex.status(session)


@router.get("/plex/sections", summary="Plex libraries, asked now")
async def plex_sections() -> dict[str, Any]:
    settings = get_app_settings()
    if not (settings.plex_url and settings.plex_token):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Save the Plex address and token first."
        )
    return await _secciones(PlexClient(), settings.plex_url)


class PlexOnScreen(BaseModel):
    url: str
    token: str


@router.post("/plex/test", summary="Test the Plex address and token on screen")
async def plex_test(body: PlexOnScreen) -> dict[str, Any]:
    url, token = (body.url.strip().rstrip("/"), body.token.strip())
    if not url or not token:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Enter the Plex address and token first.",
        )
    settings = get_app_settings()
    try:
        url = credenciales.unmasked("plex_url", url, settings.plex_url)
        token = credenciales.secret_for(
            url, token, settings.plex_url, settings.plex_token
        )
    except credenciales.BorrowedCredential as error:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)
        ) from error
    for campo, valor in (("plex_url", url), ("plex_token", token)):
        problema = setting_problem(campo, valor)
        if problema is not None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problema)
    cliente = PlexClient(
        base_url=url, token=token, circuit=CircuitBreaker(f"{CIRCUIT_NAME}-test")
    )
    try:
        respuesta = await _secciones(cliente, url)
    except HTTPException as error:
        log.warning("Test: Plex at %s failed: %s", public_url(url), error.detail)
        raise
    log.info(
        "Test: Plex %s answered at %s with %d librar(ies)",
        respuesta["version"] or "(unknown version)",
        public_url(url),
        len(respuesta["items"]),
    )
    return respuesta


async def _secciones(cliente: PlexClient, url: str) -> dict[str, Any]:
    try:
        async with cliente as plex:
            version = await plex.version()
            secciones = await plex.sections()
    except PlexUnavailable as error:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, str(error) + loopback_hint(url, "Plex")
        ) from error
    except PlexError as error:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from error
    carpetas = [
        carpeta
        for seccion in secciones
        if seccion["type"] == "artist"
        for carpeta in seccion["folders"]
        if isinstance(carpeta, str)
    ]
    return {
        "version": version,
        "items": secciones,
        "roots": avisos_plex.suggested_pairs(carpetas),
    }
