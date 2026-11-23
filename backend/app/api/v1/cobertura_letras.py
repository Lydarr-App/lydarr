from __future__ import annotations
from datetime import timedelta
from typing import Annotated, Any
from fastapi import APIRouter, Query
from sqlalchemy import func, select
from app.api.deps import Session
from app.api.v1.cobertura_biblioteca import COVERAGE_PAGE_MAX
from app.db.base import utcnow
from app.db.models import LyricChange
from app.services.cambios_letra import lyric_steps

router = APIRouter(tags=["coverage"])


@router.get("/coverage/lyric-upgrades", summary="Lyric upgrades over a period")
async def coverage_lyric_upgrades(
    session: Session,
    days: Annotated[int | None, Query(ge=1, le=36500)] = None,
    limit: Annotated[int, Query(ge=1, le=COVERAGE_PAGE_MAX)] = COVERAGE_PAGE_MAX,
) -> dict[str, Any]:
    limite = utcnow() - timedelta(days=days) if days else None
    pasos = await lyric_steps(session, since=limite)
    subidas = [paso for paso in pasos if paso.up]
    bajadas = [paso for paso in pasos if not paso.up]

    def pistas(lista: list[Any], paso: str | None = None) -> int:
        return sum((p.tracks for p in lista if paso is None or p.step == paso))

    return {
        "since": await session.scalar(select(func.min(LyricChange.detected_at))),
        "days": days,
        "tracks_upgraded": pistas(subidas),
        "found": pistas(subidas, "found"),
        "synced": pistas(subidas, "synced"),
        "went_down": {
            "tracks": pistas(bajadas),
            "lost": pistas(bajadas, "lost"),
            "unsynced": pistas(bajadas, "unsynced"),
        },
        "items": [
            {
                "lyrics_id": paso.change.lyrics_id,
                "title": paso.title,
                "artist": paso.artist,
                "from": paso.change.old_status.value,
                "to": paso.change.new_status.value,
                "step": paso.step,
                "tracks": paso.tracks,
                "when": paso.change.detected_at,
            }
            for paso in subidas[:limit]
        ],
    }
