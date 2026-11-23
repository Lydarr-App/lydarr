from __future__ import annotations
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any
from sqlalchemy import delete, select
from app.core.settings_store import get_app_settings
from app.db.base import utcnow
from app.db.enums import WebhookMode, WebhookOutcome
from app.db.models import ApiUsage, WebhookRun
from app.db.session import session_scope
from app.services.webhook_cola import INVALID_BODY, WRONG_TOKEN, Action, action_of_type

RECENT_RUNS = 20
_MAX_NAME = 300
_MAX_DETAIL = 500


async def record_run(
    *,
    received_at: datetime,
    mode: WebhookMode,
    outcome: WebhookOutcome,
    events: Mapping[str, int],
    artist_name: str | None = None,
    lidarr_id: int | None = None,
    mbid: str | None = None,
    artists: int = 1,
    lyrics_found: int = 0,
    detail: str | None = None,
) -> None:
    ahora = utcnow()
    limite = ahora - timedelta(days=get_app_settings().webhook_runs_retention_days)
    async with session_scope() as session:
        session.add(
            WebhookRun(
                received_at=received_at,
                processed_at=ahora,
                mode=mode,
                outcome=outcome,
                events=dict(events),
                artist_name=artist_name[:_MAX_NAME] if artist_name else None,
                lidarr_id=lidarr_id,
                mbid=mbid,
                artists=artists,
                lyrics_found=lyrics_found,
                detail=detail[:_MAX_DETAIL] if detail else None,
            )
        )
        await session.execute(
            delete(WebhookRun).where(WebhookRun.processed_at < limite)
        )


async def summary(*, days: int) -> dict[str, Any]:
    ahora = utcnow()
    desde = ahora - timedelta(days=days)
    async with session_scope() as session:
        uso = list(
            await session.scalars(
                select(ApiUsage).where(
                    ApiUsage.api == "webhook", ApiUsage.day >= desde.date()
                )
            )
        )
        corridas = list(
            await session.scalars(
                select(WebhookRun)
                .where(WebhookRun.processed_at >= desde)
                .order_by(WebhookRun.processed_at.desc(), WebhookRun.id.desc())
            )
        )
    especiales = {WRONG_TOKEN, INVALID_BODY}
    eventos = [fila for fila in uso if fila.endpoint not in especiales]
    pruebas = [fila for fila in eventos if fila.endpoint.lower() == "test"]
    sincronizadas = [
        corrida for corrida in corridas if corrida.outcome is WebhookOutcome.SYNCED
    ]
    return {
        "events_received": sum((fila.requests for fila in eventos)),
        "events_ignored": sum(
            (
                fila.requests
                for fila in eventos
                if action_of_type(fila.endpoint) is Action.IGNORE
            )
        ),
        "wrong_token": sum(
            (fila.requests for fila in uso if fila.endpoint == WRONG_TOKEN)
        ),
        "invalid_body": sum(
            (fila.requests for fila in uso if fila.endpoint == INVALID_BODY)
        ),
        "last_event_at": max((fila.updated_at for fila in eventos), default=None),
        "last_test_at": max((fila.updated_at for fila in pruebas), default=None),
        "artist_passes": sum(
            (1 for corrida in sincronizadas if corrida.mode is WebhookMode.NORMAL)
        ),
        "full_syncs": sum(
            (1 for corrida in sincronizadas if corrida.mode is WebhookMode.AVALANCHE)
        ),
        "lyrics_found": sum((corrida.lyrics_found for corrida in corridas)),
        "recent": [_fila(corrida) for corrida in corridas[:RECENT_RUNS]],
    }


def _fila(corrida: WebhookRun) -> dict[str, Any]:
    return {
        "id": corrida.id,
        "received_at": corrida.received_at,
        "processed_at": corrida.processed_at,
        "mode": corrida.mode.value,
        "outcome": corrida.outcome.value,
        "artist_name": corrida.artist_name,
        "artists": corrida.artists,
        "events": corrida.events,
        "lyrics_found": corrida.lyrics_found,
        "detail": corrida.detail,
    }
