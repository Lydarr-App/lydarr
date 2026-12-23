from __future__ import annotations
import os
import secrets
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Annotated
from fastapi import Cookie, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.autenticacion import COOKIE_NAME, constant_time_equals, current_session
from app.core.registro import get_logger
from app.core.settings_store import (
    get_app_settings,
    save_app_settings,
    save_host_settings,
)
from app.db.base import utcnow
from app.db.models import ApiUsage
from app.db.session import get_db_session, session_scope
from app.services import presencia
from app.services.webhook_cola import WRONG_TOKEN

log = get_logger("Api")
Session = Annotated[AsyncSession, Depends(get_db_session)]
BATCH_MAX = 500


def presence_or_409(path: str | os.PathLike[str], message: str) -> presencia.Presence:
    hay = presencia.presence(path)
    if hay is presencia.Presence.UNKNOWN:
        raise HTTPException(status.HTTP_409_CONFLICT, message)
    return hay


def pct(part: int, whole: int) -> float:
    return round(100 * part / whole, 1) if whole else 0.0


def lyrics_pct(synced: int, plain: int, instrumental: int, total: int) -> float:
    return pct(synced + plain, total - instrumental)


_SECRET_BYTES = {"api_key": 16, "webhook_token": 16, "auth_secret": 32}


def new_secret(field: str) -> str:
    return secrets.token_hex(_SECRET_BYTES[field])


@dataclass(frozen=True, slots=True)
class Page:
    limit: int
    offset: int


def page_head(total: int | None, page: Page) -> dict[str, int]:
    return {"total": total or 0, "limit": page.limit, "offset": page.offset}


def _paginator(campo: str) -> Callable[..., Page]:

    def paginate(
        limit: Annotated[int | None, Query(ge=1)] = None,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> Page:
        settings = get_app_settings()
        size = getattr(settings, campo) if limit is None else limit
        return Page(limit=min(size, settings.page_size_max), offset=offset)

    return paginate


MAX_DAYS = 36500
Pagination = Annotated[Page, Depends(_paginator("page_size_default"))]
ArtistPagination = Annotated[Page, Depends(_paginator("artists_page_size"))]


async def require_api_key(
    request: Request, x_api_key: Annotated[str | None, Header(alias="X-Api-Key")] = None
) -> None:
    settings = get_app_settings()
    if not settings.api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Lydarr has not generated its API key yet.",
        )
    if x_api_key and constant_time_equals(x_api_key, settings.api_key):
        return
    note_rejection("/api/v1", request, what="API key")
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or missing API key."
    )


async def require_api_key_or_session(
    request: Request,
    x_api_key: Annotated[str | None, Header(alias="X-Api-Key")] = None,
    session_cookie: Annotated[str | None, Cookie(alias=COOKIE_NAME)] = None,
) -> None:
    settings = get_app_settings()
    if current_session(session_cookie, settings.auth_secret, settings.auth_method):
        return
    await require_api_key(request, x_api_key)


async def require_webhook_token(
    request: Request,
    x_webhook_token: Annotated[str | None, Header(alias="X-Webhook-Token")] = None,
) -> None:
    expected = get_app_settings().webhook_token
    provided = x_webhook_token
    if not expected or not provided or (not constant_time_equals(provided, expected)):
        await count_usage("webhook", WRONG_TOKEN, rejected=True)
        note_rejection("the webhook", request, what="token")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing webhook token.",
        )


async def ensure_secrets() -> None:
    settings = get_app_settings()
    changes = {}
    if not settings.api_key:
        await save_host_settings({"api_key": new_secret("api_key")})
    if not settings.webhook_token:
        changes["webhook_token"] = new_secret("webhook_token")
    if not settings.auth_secret:
        changes["auth_secret"] = new_secret("auth_secret")
    if changes:
        async with session_scope() as session:
            await save_app_settings(session, changes)


WRONG_KEY = "(wrong key)"
_RECHAZO_CADA_S = 60.0
_rechazos: dict[str, tuple[float, int]] = {}
_MAX_RUTA_RECHAZADA = 120


def note_rejection(door: str, request: Request, *, what: str) -> None:
    ahora = time.monotonic()
    ultima, callados = _rechazos.get(door, (None, 0))
    if ultima is not None and ahora - ultima < _RECHAZO_CADA_S:
        _rechazos[door] = (ultima, callados + 1)
        return
    _rechazos[door] = (ahora, 0)
    origen = request.client.host if request.client else "unknown"
    ruta = request.url.path[:_MAX_RUTA_RECHAZADA]
    mas = f" ({callados} more since the last line)" if callados else ""
    log.warning(
        "Rejected a call to %s without a valid %s from %s: %s %s%s",
        door,
        what,
        origen,
        request.method,
        ruta,
        mas,
    )


_AVISO_DE_CONTEO_CADA_S = 60.0
_ultimo_aviso_de_conteo: float | None = None


async def count_usage(api: str, endpoint: str, **marcas: bool) -> None:
    try:
        await record_usage(api, endpoint, **marcas)
    except Exception as error:
        _aviso_de_conteo(error)


def _aviso_de_conteo(error: Exception) -> None:
    global _ultimo_aviso_de_conteo
    ahora = time.monotonic()
    if (
        _ultimo_aviso_de_conteo is not None
        and ahora - _ultimo_aviso_de_conteo < _AVISO_DE_CONTEO_CADA_S
    ):
        return
    _ultimo_aviso_de_conteo = ahora
    log.warning("Could not count a call to the API: %s", type(error).__name__)


async def record_usage(
    api: str,
    endpoint: str,
    *,
    served_local: bool = False,
    forwarded: bool = False,
    error: bool = False,
    rejected: bool = False,
) -> None:
    ahora = utcnow()
    sumas = {
        "requests": 1,
        "served_local": int(served_local),
        "forwarded": int(forwarded),
        "errors": int(error),
        "rejected": int(rejected),
    }
    tabla = ApiUsage.__table__
    sentencia = sqlite_insert(tabla).values(
        day=ahora.date(),
        api=api,
        endpoint=endpoint,
        created_at=ahora,
        updated_at=ahora,
        **sumas,
    )
    sentencia = sentencia.on_conflict_do_update(
        index_elements=["day", "api", "endpoint"],
        set_={
            **{campo: tabla.c[campo] + sentencia.excluded[campo] for campo in sumas},
            "updated_at": ahora,
        },
    )
    async with session_scope() as session:
        await session.execute(sentencia)


def masked(value: str) -> str:
    if not value:
        return ""
    return f"{'•' * 12}{value[-4:]}"


def sort_column(sort: str, allowed: Iterable[str]) -> str:
    permitidas = sorted(allowed)
    if sort not in permitidas:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Unknown sort column: {sort[:40]!r}. Valid: {', '.join(permitidas)}.",
        )
    return sort


__all__ = [
    "ArtistPagination",
    "BATCH_MAX",
    "MAX_DAYS",
    "WRONG_KEY",
    "Page",
    "Pagination",
    "Session",
    "count_usage",
    "ensure_secrets",
    "lyrics_pct",
    "masked",
    "new_secret",
    "note_rejection",
    "page_head",
    "pct",
    "presence_or_409",
    "record_usage",
    "require_api_key",
    "require_api_key_or_session",
    "require_webhook_token",
    "sort_column",
]
