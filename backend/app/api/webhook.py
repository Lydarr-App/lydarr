from __future__ import annotations
from typing import Annotated, Any
from fastapi import APIRouter, Depends, HTTPException, Request, status
from app.api.deps import count_usage, require_api_key, require_webhook_token
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings
from app.db.base import utcnow
from app.services.webhook_cola import (
    INVALID_BODY,
    Action,
    artist_of,
    event_type_of,
    get_queue,
)
from app.services.webhook_corridas import summary
from app.services.webhook_proceso import get_processor

router = APIRouter(tags=["webhook"])
log = get_logger("WebhookReceiver")


@router.post("/webhook/lidarr", status_code=status.HTTP_202_ACCEPTED)
async def receive(
    request: Request, _token: Annotated[None, Depends(require_webhook_token)] = None
) -> dict[str, Any]:
    payload = await _read_payload(request)
    cola = get_queue()
    accion = await cola.add(payload)
    await count_usage("webhook", event_type_of(payload))
    artista = artist_of(payload)
    log.info(
        "Lidarr event %s for %s: %s",
        event_type_of(payload),
        (artista.name or "an unnamed artist")[:120] if artista else "no artist",
        "ignored" if accion is Action.IGNORE else accion.value,
    )
    log.trace("Event body: %s", payload)
    return {
        "action": accion.value,
        "queued_artists": cola.pending_artists,
        "received_at": utcnow(),
    }


@router.get("/webhook/status", dependencies=[Depends(require_api_key)])
async def webhook_status(days: int = 7) -> dict[str, Any]:
    cola = get_queue()
    return {
        "mode": get_processor().mode,
        "pending_artists": cola.pending_artists,
        "window_seconds": get_app_settings().webhook_window_s,
        **await summary(days=max(1, min(days, 90))),
    }


async def _read_payload(request: Request) -> dict[str, Any]:
    try:
        data = await request.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        await count_usage("webhook", INVALID_BODY, error=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Expected the JSON body of Lidarr's Webhook connection.",
        )
    return data
