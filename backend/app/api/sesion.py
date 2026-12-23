from __future__ import annotations
import asyncio
import time
from typing import Annotated, Any
from fastapi import APIRouter, Body, Cookie, HTTPException, Request, Response, status
from app.core.autenticacion import (
    COOKIE_NAME,
    Session,
    constant_time_equals,
    current_session,
    issue_session,
    read_session,
    session_expiry,
    verify_password,
)
from app.core.red import host_is_trusted, host_without_port, is_local
from app.core.registro import acotado, get_logger
from app.core.settings_store import get_app_settings

router = APIRouter(tags=["session"])
log = get_logger("Auth")
_FAILED_LOGIN_DELAY_S = 1.0
_LOCAL_USER = "local"


@router.get("/session")
async def read_current_session(
    request: Request,
    response: Response,
    session_cookie: Annotated[str | None, Cookie(alias=COOKIE_NAME)] = None,
) -> dict[str, Any]:
    settings = get_app_settings()
    if not host_is_trusted(request):
        nombre = host_without_port(_host(request))
        log.warning("Session refused for an unexpected host: %s", nombre)
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"{nombre} is not in Host names. Add it in Settings › General › Host names, or to AllowedHosts in config.xml.",
        )
    sesion = current_session(session_cookie, settings.auth_secret, settings.auth_method)
    sin_contrasena = settings.auth_method == "except_local" and is_local(request)
    if sesion is None and sin_contrasena:
        sesion = Session(username=_LOCAL_USER, network=True)
        set_session_cookie(response, request, sesion, settings)
        log.debug("Session granted to %s without a password", _client(request))
    elif sesion is not None and session_cookie is not None:
        _renovar_si_queda_poco(response, request, sesion, session_cookie, settings)
    username = sesion.username if sesion is not None else None
    return {
        "auth_method": settings.auth_method,
        "authenticated": username is not None,
        "username": username,
        "local": sesion is not None and sesion.network,
        "can_sign_out": sesion is not None
        and (not sesion.network)
        and (not sin_contrasena),
        "api_key": settings.api_key if username is not None else None,
        "session_hours": settings.auth_session_hours,
        "sign_in_available": bool(
            settings.auth_username and settings.auth_password_hash
        ),
    }


def _renovar_si_queda_poco(
    response: Response, request: Request, sesion: Session, token: str, settings: Any
) -> None:
    vence = session_expiry(token, settings.auth_secret)
    if vence is None:
        return
    entera = settings.auth_session_hours * 3600
    if vence - int(time.time()) > entera // 2:
        return
    set_session_cookie(response, request, sesion, settings)
    log.debug("Session renewed before it expired")


def set_session_cookie(
    response: Response, request: Request, sesion: Session, settings: Any
) -> None:
    token = issue_session(
        sesion.username,
        settings.auth_secret,
        hours=settings.auth_session_hours,
        network=sesion.network,
    )
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=settings.auth_session_hours * 3600,
        httponly=True,
        samesite="lax",
        secure=_llego_por_https(request),
    )


def _llego_por_https(request: Request) -> bool:
    if request.url.scheme == "https":
        return True
    reenviado = request.headers.get("x-forwarded-proto", "")
    return reenviado.split(",")[0].strip().lower() == "https"


@router.post("/session")
async def sign_in(
    request: Request, response: Response, credentials: Annotated[dict[str, str], Body()]
) -> dict[str, Any]:
    settings = get_app_settings()
    if not settings.auth_username or not settings.auth_password_hash:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "No username and password are set, so there is nothing to sign in to. Set them in Settings, General, Security.",
        )
    username = credentials.get("username", "")
    password = credentials.get("password", "")
    user_ok = constant_time_equals(username, settings.auth_username)
    password_ok = await asyncio.to_thread(
        verify_password, password, settings.auth_password_hash
    )
    if not (user_ok and password_ok):
        log.warning("Failed sign-in from %s", _client(request))
        await asyncio.sleep(_FAILED_LOGIN_DELAY_S)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong username or password.")
    set_session_cookie(
        response, request, Session(username=username, network=False), settings
    )
    log.info("Signed in as %s from %s", username, _client(request))
    return {"authenticated": True, "username": username, "api_key": settings.api_key}


@router.delete("/session")
async def sign_out(
    request: Request,
    response: Response,
    session_cookie: Annotated[str | None, Cookie(alias=COOKIE_NAME)] = None,
) -> dict[str, Any]:
    sesion = (
        read_session(session_cookie, get_app_settings().auth_secret)
        if session_cookie
        else None
    )
    response.delete_cookie(
        COOKIE_NAME, httponly=True, samesite="lax", secure=_llego_por_https(request)
    )
    if sesion is not None:
        log.info("Signed out %s from %s", sesion.username, _client(request))
    return {"authenticated": False}


def _host(request: Request) -> str:
    return acotado(request.headers.get("host", "unknown"))


def _client(request: Request) -> str:
    return request.client.host if request.client else "unknown"
