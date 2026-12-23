from __future__ import annotations
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.enums import MessageLevel
from app.services.mensajes import clear_message, message_detail, raise_message
from app.services.rutas import discarded_roots

MESSAGE_ROOTS_DISCARDED = "library_roots_discarded"
MESSAGE_MAPPING_REMOVED = "library_root_mapping_removed"
_TOPE_PARES = 10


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


async def report_removed_mappings(
    session: AsyncSession, retirados: list[tuple[str, str, str]]
) -> None:
    previo = await message_detail(session, MESSAGE_MAPPING_REMOVED) or {}
    pares = {
        (str(par.get("lidarr")), str(par.get("local"))): par
        for par in previo.get("mappings", [])
        if isinstance(par, dict)
    }
    for origen, destino, motivo in retirados:
        pares.pop((origen, destino), None)
        pares[origen, destino] = {"lidarr": origen, "local": destino, "reason": motivo}
    await raise_message(
        session,
        MESSAGE_MAPPING_REMOVED,
        level=MessageLevel.WARNING,
        detail={"mappings": list(pares.values())[-_TOPE_PARES:]},
    )


__all__ = [
    "MESSAGE_MAPPING_REMOVED",
    "MESSAGE_ROOTS_DISCARDED",
    "report_discarded_roots",
    "report_removed_mappings",
]
