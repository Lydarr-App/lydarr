from __future__ import annotations
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.enums import MessageLevel
from app.services.mensajes import clear_message, raise_message
from app.services.rutas import discarded_roots

MESSAGE_ROOTS_DISCARDED = "library_roots_discarded"


async def report_discarded_roots(session: AsyncSession) -> None:
    descartadas = discarded_roots()
    if not descartadas:
        await clear_message(session, MESSAGE_ROOTS_DISCARDED)
        return
    await raise_message(
        session,
        MESSAGE_ROOTS_DISCARDED,
        level=MessageLevel.WARNING,
        detail={"roots": descartadas},
        detection=False,
    )


__all__ = ["MESSAGE_ROOTS_DISCARDED", "report_discarded_roots"]
