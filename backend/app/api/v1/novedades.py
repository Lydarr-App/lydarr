from typing import Any
from fastapi import APIRouter
from app import __version__
from app.api.deps import Session
from app.db.session import session_scope
from app.services import versiones

router = APIRouter(prefix="/whats-new", tags=["whats-new"])


@router.get("", summary="Release notes not seen yet, newest first")
async def whats_new(session: Session) -> dict[str, Any]:
    return {
        "version": __version__,
        "unseen": await versiones.unseen_notes(session, __version__),
    }


@router.get("/current", summary="Release notes of the running version")
async def whats_new_current() -> dict[str, Any]:
    return {"version": __version__, "notes": versiones.notes_of(__version__)}


@router.post("/seen", summary="Mark the running version's notes as seen")
async def whats_new_seen() -> dict[str, Any]:
    async with session_scope() as session:
        await versiones.mark_seen(session, __version__)
    return {"version": __version__}
