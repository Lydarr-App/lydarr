from __future__ import annotations
from datetime import timedelta
from typing import Any
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.registro import mask_detail
from app.db.base import utcnow
from app.db.enums import MessageLevel
from app.db.models import Message

_RANK = {MessageLevel.INFO: 0, MessageLevel.WARNING: 1, MessageLevel.ERROR: 2}


async def raise_message(
    session: AsyncSession,
    key: str,
    *,
    level: MessageLevel = MessageLevel.WARNING,
    detail: dict[str, Any] | None = None,
    detection: bool = True,
    red_after: timedelta | None = None,
) -> Message:
    detail = mask_detail(detail)
    existing = await session.scalar(select(Message).where(Message.key == key))
    if existing is not None:
        if red_after is not None and utcnow() - existing.created_at >= red_after:
            level = MessageLevel.ERROR
        subio = _RANK[level] > _RANK[existing.level]
        existing.level = level
        existing.detail = detail
        existing.updated_at = utcnow()
        if detection:
            existing.occurrences = (existing.occurrences or 1) + 1
        if detection or subio:
            existing.read_at = None
        return existing
    message = Message(key=key, level=level, detail=detail, occurrences=1)
    session.add(message)
    return message


async def message_detail(session: AsyncSession, key: str) -> dict[str, Any] | None:
    message = await session.scalar(select(Message).where(Message.key == key))
    return message.detail if message is not None else None


async def clear_message(session: AsyncSession, key: str) -> bool:
    result = await session.execute(delete(Message).where(Message.key == key))
    return bool(result.rowcount)


async def message_exists(session: AsyncSession, key: str) -> bool:
    return (
        await session.scalar(select(Message.id).where(Message.key == key)) is not None
    )
