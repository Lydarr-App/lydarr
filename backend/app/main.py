from __future__ import annotations
import asyncio
import contextlib
import json
import re
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from app import __version__
from app.api import lrclib as lrclib_api
from app.api import ping, sesion, webhook
from app.api.deps import count_usage, ensure_secrets, require_api_key_or_session
from app.api.v1 import audio as audio_api
from app.api.v1 import imagenes as imagenes_api
from app.api.v1 import router as v1_router
from app.core import sin_servir
from app.core.autenticacion import COOKIE_NAME
from app.core.config import get_settings
from app.core.planificador import get_scheduler
from app.core.privado import privatiza_base, privatiza_config_xml, privatiza_respaldos
from app.core.registro import configure_logging, get_logger, mask_secrets, named
from app.core.settings_store import (
    MESSAGE_ACCESS_FELL_BACK,
    MESSAGE_AUDIO_EXTENSIONS_FELL_BACK,
    MESSAGE_AUDIO_EXTENSIONS_IGNORED,
    MESSAGE_BIND_ADDRESS_FELL_BACK,
    MESSAGE_LRCLIB_FELL_BACK,
    audio_extensions_fell_back_on_load,
    audio_extensions_ignored_on_load,
    audio_extensions_notice,
    bind_address_fell_back,
    ensure_host_config,
    get_app_settings,
    host_config,
    host_config_path,
    is_configured,
    load_app_settings,
    load_app_settings_sync,
    load_host_config,
    lrclib_fell_back_on_load,
    mounted_url_base,
    seed_from_environment,
    widened_access_on_load,
)
from app.db.enums import MessageLevel
from app.db.migraciones import Unavailable, open_database_async
from app.db.session import dispose_engine, session_scope
from app.services import (
    acceso,
    conversion,
    lidarr_config,
    nivel_elevado,
    presencia,
    reinicio,
    respaldos,
    versiones,
    webhook_proceso,
)
from app.services.audio import warm_codec_table
from app.services.avisos_raices import report_discarded_roots
from app.services.mensajes import clear_message, raise_message
from app.services.reciclaje import mark_recycle_folders
from app.services.rutas import warm_roots
from app.services.tareas import release_orphan_locks

log = get_logger("Lydarr")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    anterior = await asyncio.to_thread(respaldos.apply_pending)
    fallo = await open_database_async()
    if fallo is not None and anterior is not None:
        await asyncio.to_thread(
            respaldos.undo, anterior, "it could not be brought up to this version"
        )
        fallo = await open_database_async()
    await asyncio.to_thread(privatiza_base, get_settings().database_path)
    await asyncio.to_thread(privatiza_config_xml, host_config_path())
    await asyncio.to_thread(privatiza_respaldos, get_settings().backups_path)
    seeded: list[str] = []
    if fallo is None:
        try:
            await asyncio.to_thread(ensure_host_config)
            leido = await asyncio.to_thread(load_host_config)
            if leido is not None and leido.unreadable:
                fallo = Unavailable(
                    f"{host_config_path()} cannot be read: {'; '.join(leido.problems)} Fix it, or delete it and Lydarr writes a new one with a new API key, then restart."
                )
        except OSError as error:
            log.exception("config.xml cannot be written")
            fallo = Unavailable(
                f"{host_config_path()} cannot be written: {error.strerror or error}. Check the permissions of the config folder."
            )
    if fallo is None:
        try:
            async with session_scope() as session:
                await load_app_settings(session)
                seeded = await seed_from_environment(session)
            await ensure_secrets()
            await respaldos.report_outcome()
        except (SQLAlchemyError, sqlite3.Error) as error:
            log.exception("The database cannot be read")
            fallo = Unavailable(
                f"The database at {get_settings().database_path} cannot be read: {type(error).__name__}: {mask_secrets(str(error))}."
            )
    if fallo is not None:
        sin_servir.activate(fallo)
        log.error("Lydarr is not serving: %s", fallo.detail)
        try:
            yield
        finally:
            await dispose_engine()
        return
    sin_servir.deactivate()
    configure_logging()
    try:
        restored = await nivel_elevado.enforce()
        if restored is not None:
            log.info(
                "Log level went back to %s on startup: its grace period expired",
                restored,
            )
    except Exception:
        log.exception("The elevated log level check failed on startup; carrying on")
    try:
        ensanchados = widened_access_on_load()
        if ensanchados:
            async with session_scope() as session:
                await raise_message(
                    session,
                    MESSAGE_ACCESS_FELL_BACK,
                    level=MessageLevel.ERROR,
                    detail={"fell_back": list(ensanchados)},
                )
    except Exception:
        log.exception("The access fallback notice failed on startup; carrying on")
    try:
        leido = host_config()
        async with session_scope() as session:
            if leido is not None and leido.problems:
                await raise_message(
                    session,
                    MESSAGE_CONFIG_XML_PROBLEMS,
                    level=MessageLevel.ERROR if leido.closed else MessageLevel.WARNING,
                    detail={"problems": list(leido.problems), "closed": leido.closed},
                )
            else:
                await clear_message(session, MESSAGE_CONFIG_XML_PROBLEMS)
    except Exception:
        log.exception("The config.xml notice failed on startup; carrying on")
    try:
        problema = bind_address_fell_back()
        if problema is not None:
            async with session_scope() as session:
                await raise_message(
                    session,
                    MESSAGE_BIND_ADDRESS_FELL_BACK,
                    level=MessageLevel.ERROR,
                    detail={"problem": problema},
                )
    except Exception:
        log.exception("The bind address notice failed on startup; carrying on")
    try:
        async with session_scope() as session:
            fuera = audio_extensions_fell_back_on_load()
            if fuera:
                await raise_message(
                    session,
                    MESSAGE_AUDIO_EXTENSIONS_FELL_BACK,
                    level=MessageLevel.WARNING,
                    detail=audio_extensions_notice(fuera),
                )
            else:
                await clear_message(session, MESSAGE_AUDIO_EXTENSIONS_FELL_BACK)
            ignoradas = audio_extensions_ignored_on_load()
            if ignoradas:
                await raise_message(
                    session,
                    MESSAGE_AUDIO_EXTENSIONS_IGNORED,
                    level=MessageLevel.WARNING,
                    detail=audio_extensions_notice(ignoradas),
                )
            else:
                await clear_message(session, MESSAGE_AUDIO_EXTENSIONS_IGNORED)
    except Exception:
        log.exception("The audio extensions notice failed on startup; carrying on")
    try:
        async with session_scope() as session:
            caidos = lrclib_fell_back_on_load()
            if caidos:
                await raise_message(
                    session,
                    MESSAGE_LRCLIB_FELL_BACK,
                    level=MessageLevel.WARNING,
                    detail={"fell_back": list(caidos)},
                )
            else:
                await clear_message(session, MESSAGE_LRCLIB_FELL_BACK)
    except Exception:
        log.exception("The LRCLIB servers notice failed on startup; carrying on")
    try:
        async with session_scope() as session:
            await versiones.record_startup(session, __version__)
    except Exception:
        log.exception("Recording the app version failed on startup; carrying on")
    try:
        await asyncio.wait_for(
            asyncio.shield(asyncio.to_thread(warm_roots)),
            timeout=get_app_settings().disk_space_timeout_s,
        )
    except TimeoutError:
        log.warning("The root folders did not answer in time on startup")
    except Exception:
        log.exception("Warming the root folders failed on startup; carrying on")
    try:
        await asyncio.wait_for(
            asyncio.shield(asyncio.to_thread(mark_recycle_folders)),
            timeout=get_app_settings().disk_space_timeout_s,
        )
    except TimeoutError:
        log.warning("The recycle bin did not answer in time on startup")
    except Exception:
        log.exception("Marking the recycle bin failed on startup; carrying on")
    try:
        async with session_scope() as session:
            await report_discarded_roots(session)
    except Exception:
        log.exception("The discarded roots notice failed on startup; carrying on")
    try:
        async with session_scope() as session:
            await acceso.report_trusted_hosts(session)
    except Exception:
        log.exception("The host names notice failed on startup; carrying on")
    try:
        async with session_scope() as session:
            if await warm_codec_table():
                await clear_message(session, MESSAGE_CODEC_TABLE_FELL_BACK)
            else:
                await raise_message(
                    session,
                    MESSAGE_CODEC_TABLE_FELL_BACK,
                    level=MessageLevel.WARNING,
                    detail={"ffmpeg_path": get_app_settings().ffmpeg_path},
                )
    except Exception:
        log.exception("The codec table could not be read on startup; carrying on")
    settings = get_app_settings()
    log.info("Lydarr %s starting, log level %s", __version__, settings.log_level)
    if seeded:
        log.info("Settings seeded from the environment: %s", ", ".join(seeded))
    if not is_configured():
        log.warning(
            "Not configured: the Lidarr connection is missing. Nothing will run until it is completed in Settings"
        )
    if not settings.auth_username or not settings.auth_password_hash:
        log.warning(
            "No username and password are set. Anyone reaching Lydarr from one of your networks gets in without one, and nobody else can get in at all — including you, if you reach it through a reverse proxy, because a forwarded request never counts as local. Set them in Settings, General, Security while you still can"
        )
    await lidarr_config.read_now()
    orphans = await release_orphan_locks()
    if orphans:
        log.warning(
            "%d task locks were still held from a previous run and were released",
            orphans,
        )
    scheduler = get_scheduler()
    scheduler.start()
    log.info("Scheduler started with %d tasks", len(scheduler.jobs))
    procesador = asyncio.create_task(webhook_proceso.run_forever())
    cruce = asyncio.create_task(_avisar_cruce_al_arrancar())
    try:
        await conversion.start()
    except Exception:
        log.exception("The transcoding folder could not be emptied; carrying on")
    try:
        yield
    finally:
        log.info("Lydarr shutting down")
        bucle = asyncio.get_running_loop()
        hasta = bucle.time() + get_app_settings().shutdown_grace_s
        try:
            await conversion.stop()
        except Exception:
            log.exception("The transcoding folder could not be emptied on shutdown")
        if not cruce.done():
            await asyncio.wait({cruce}, timeout=max(0.0, hasta - bucle.time()))
        for tarea in (procesador, cruce):
            tarea.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await tarea
        await scheduler.shutdown()
        await dispose_engine()


async def _avisar_cruce_al_arrancar() -> None:
    try:
        async with session_scope() as session:
            await lidarr_config.refresh_own_folder_overlap(session)
    except Exception:
        log.exception("The own folder overlap check failed on startup; carrying on")


_MAX_VALIDATION_DETAILS = 20


async def _cuerpo_invalido(request: Request, error: Exception) -> JSONResponse:
    detalles = []
    if isinstance(error, RequestValidationError):
        for fallo in error.errors():
            detalles.append(
                {
                    "loc": [str(parte) for parte in fallo.get("loc", ())],
                    "msg": str(fallo.get("msg", "")),
                    "type": str(fallo.get("type", "")),
                }
            )
    log.warning(
        "Invalid request body on %s: %s",
        request.url.path,
        named([f"{'.'.join(d['loc'])[:80]}: {d['msg'][:120]}" for d in detalles])
        or "unknown",
    )
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={"detail": detalles[:_MAX_VALIDATION_DETAILS]},
    )


async def _unhandled(request: Request, error: Exception) -> JSONResponse:
    log.error(
        "Unhandled error on %s %s: %s",
        request.method,
        request.url.path,
        error,
        exc_info=True,
    )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "detail": f"{type(error).__name__}: {mask_secrets(str(error))} — the technical log has the full trace."
        },
    )


MESSAGE_CODEC_TABLE_FELL_BACK = "codec_table_fell_back"
MESSAGE_CONFIG_XML_PROBLEMS = "config_xml_problems"


def create_app() -> FastAPI:
    configure_logging()
    load_host_config()
    load_app_settings_sync()
    app = FastAPI(
        title="Lydarr",
        version=__version__,
        summary="Lyrics manager for Lidarr-managed music libraries",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_exception_handler(Exception, _unhandled)
    app.add_exception_handler(RequestValidationError, _cuerpo_invalido)
    app.add_middleware(ApiUsageMiddleware)
    app.add_middleware(sin_servir.UnavailableMiddleware, base=_url_base())
    app.add_middleware(DefaultHeadersMiddleware)
    app.add_middleware(BodyLimitMiddleware)
    base = _url_base()
    reinicio.running_url_base = base
    reinicio.anotar_donde_escucha()
    app.include_router(v1_router, prefix=base)
    for lectura in (imagenes_api.router, audio_api.router):
        app.include_router(
            lectura,
            prefix=f"{base}/api/v1",
            dependencies=[Depends(require_api_key_or_session)],
        )
    app.include_router(lrclib_api.router, prefix=f"{base}/api")
    app.include_router(webhook.router, prefix=f"{base}/api")
    app.include_router(sesion.router, prefix=f"{base}/api")
    app.include_router(ping.router, prefix=base)
    _mount_frontend(app, base)
    return app


def _url_base() -> str:
    return mounted_url_base(get_app_settings().url_base)


def _mount_frontend(app: FastAPI, base: str = "") -> None:
    dist = get_settings().frontend_dir
    if presencia.presence(dist / "index.html") is not presencia.Presence.FILE:
        log.info("Frontend not found at %s, serving the API only", dist)
        return
    app.mount(base or "/", _NoCacheIndex(directory=dist, html=True), name="frontend")
    log.info("Serving the frontend from %s", dist)


class _NoCacheIndex(StaticFiles):
    def is_not_modified(self, response_headers, request_headers) -> bool:
        if response_headers.get("content-type", "").startswith("text/html"):
            return False
        return super().is_not_modified(response_headers, request_headers)

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        html = response.headers.get("content-type", "").startswith("text/html")
        response.headers["Cache-Control"] = (
            "no-store, must-revalidate"
            if html
            else "public, max-age=31536000, immutable"
        )
        return response


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        tope = get_app_settings().max_request_body_kb * 1024
        headers = Headers(scope=scope)
        declarado = headers.get("content-length")
        if declarado is not None:
            try:
                if int(declarado) > tope:
                    await _demasiado_grande(send, tope)
                    return
            except ValueError:
                pass
        leidos = 0
        cortado = False
        empezo = False

        async def contando() -> Message:
            nonlocal leidos, cortado
            message = await receive()
            if message["type"] == "http.request":
                leidos += len(message.get("body", b""))
                if leidos > tope:
                    cortado = True
                    return {"type": "http.request", "body": b"", "more_body": False}
            return message

        async def respondiendo(message: Message) -> None:
            nonlocal empezo
            if message["type"] == "http.response.start":
                if cortado:
                    await _demasiado_grande(send, tope)
                    return
                empezo = True
            elif cortado and (not empezo):
                return
            await send(message)

        await self.app(scope, contando, respondiendo)


async def _demasiado_grande(send: Send, tope: int) -> None:
    cuerpo = json.dumps(
        {"detail": f"The request body is larger than the {tope // 1024} KB limit."}
    ).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(cuerpo)).encode()),
                (b"cache-control", b"no-store"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": cuerpo})


_RAIZ_API_PROPIA = "/api/v1"


class ApiUsageMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or _RAIZ_API_PROPIA not in scope["path"]:
            await self.app(scope, receive, send)
            return
        if COOKIE_NAME in Request(scope).cookies:
            await self.app(scope, receive, send)
            return
        estado = 500

        async def mirando(message: Message) -> None:
            nonlocal estado
            if message["type"] == "http.response.start":
                estado = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, mirando)
        finally:
            ruta = getattr(scope.get("route"), "path", "")
            plantilla = ruta.partition(_RAIZ_API_PROPIA)[2] or ruta
            plantilla = re.sub("\\{([^}:]+):[^}]+\\}", "{\\1}", plantilla)
            if plantilla:
                await count_usage(
                    "v1",
                    f"{scope['method']} {plantilla}",
                    error=estado >= 500,
                    rejected=estado == 401,
                )


_CABECERAS_POR_OMISION: dict[str, str] = {
    "cache-control": "no-store",
    "x-frame-options": "DENY",
    "content-security-policy": "frame-ancestors 'none'",
    "x-content-type-options": "nosniff",
}


class DefaultHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def con_cabecera(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for nombre, valor in _CABECERAS_POR_OMISION.items():
                    if nombre not in headers:
                        headers[nombre] = valor
            await send(message)

        await self.app(scope, receive, con_cabecera)


app = create_app()
