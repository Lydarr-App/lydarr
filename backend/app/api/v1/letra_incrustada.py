from __future__ import annotations
from typing import Annotated, Any, Literal
from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from app.api.deps import Session
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings
from app.processes import p6_escritura

log = get_logger("EmbeddedLyrics")
router = APIRouter(tags=["embedded lyrics"])
Accion = Literal["remove", "replace"]


@router.get(
    "/embedded-lyrics/preview",
    summary="How many files an Embedded lyrics setting would touch",
)
async def preview(
    session: Session, setting: Annotated[Accion, Query()]
) -> dict[str, Any]:
    return {"setting": setting, **await p6_escritura.embedded_preview(session, setting)}


class ExistingRequest(BaseModel):
    setting: Accion
    apply: bool


@router.post(
    "/embedded-lyrics/existing",
    summary="Apply Embedded lyrics to what is already in the library, or only to new",
)
async def existing(body: ExistingRequest, session: Session) -> dict[str, Any]:
    if get_app_settings().embedded_lyrics != body.setting:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Save the Embedded lyrics setting first, then choose what it applies to.",
        )
    if body.apply:
        from app.core.planificador import get_scheduler

        encolada = get_scheduler().pedir_turno(
            p6_escritura.TASK_EMBEDDED, motivo="the user applied it to existing files"
        )
        log.info("Embedded lyrics (%s) asked for on existing files", body.setting)
        return {"setting": body.setting, "queued": encolada}
    marcados = await p6_escritura.mark_embedded_as_seen(session, body.setting)
    await session.commit()
    log.info(
        "Embedded lyrics (%s) applies to new files only; %d left as they are",
        body.setting,
        marcados,
    )
    return {"setting": body.setting, "left_as_they_are": marcados}
