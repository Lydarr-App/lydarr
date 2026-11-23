from __future__ import annotations
from datetime import UTC, datetime, timedelta
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.registro import (
    ELEVATED_LEVELS,
    SELECTABLE_LEVELS,
    configure_logging,
    get_logger,
)
from app.core.settings_store import (
    get_app_settings,
    save_app_settings,
    save_host_settings,
)
from app.db.base import utcnow
from app.db.enums import ActionType, MessageLevel
from app.db.models import Message
from app.db.session import session_scope
from app.services.historial import record_action
from app.services.mensajes import clear_message, raise_message

log = get_logger("LogLevel")
MESSAGE_KEY = "log_level_elevated"
ELEVATED = ELEVATED_LEVELS
GRACE = timedelta(minutes=30)
EXTENSION = timedelta(minutes=30)
NOTICE_LEAD = timedelta(minutes=2)
CHECK_INTERVAL = timedelta(seconds=120)
CLOCK_TOLERANCE = timedelta(minutes=5)
FURTHEST_DEADLINE = max(GRACE, EXTENSION) + CLOCK_TOLERANCE
_DEADLINE_SHOWN = 64


def _parse(value: str) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except (ValueError, TypeError, OverflowError):
        log.warning(
            "The stored log level deadline is unreadable: %r", value[:_DEADLINE_SHOWN]
        )
        return utcnow() - timedelta(seconds=1)
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC).replace(tzinfo=None)
    if parsed > utcnow() + FURTHEST_DEADLINE:
        log.warning(
            "The stored log level deadline is further out than any real one (%r); treating it as expired",
            value[:_DEADLINE_SHOWN],
        )
        return utcnow() - timedelta(seconds=1)
    return parsed


def _restore_target() -> str:
    stored = get_app_settings().log_level_previous
    if not stored or stored not in SELECTABLE_LEVELS or stored in ELEVATED:
        return "info"
    return stored


async def note_level_change(session: AsyncSession, previous: str, current: str) -> None:
    if current in ELEVATED:
        vigente = _parse(get_app_settings().log_level_expires_at)
        if previous == current and vigente is not None and (utcnow() < vigente):
            return
        anterior = previous if previous not in ELEVATED else ""
        cambios: dict[str, Any] = {
            "log_level_expires_at": (utcnow() + GRACE).isoformat()
        }
        if anterior:
            cambios["log_level_previous"] = anterior
        await save_app_settings(session, cambios)
        log.info(
            "Log level raised to %s; it goes back to %s in %d minutes unless you say otherwise",
            current,
            _restore_target(),
            GRACE.total_seconds() // 60,
        )
        return
    if previous in ELEVATED:
        await save_app_settings(
            session, {"log_level_expires_at": "", "log_level_previous": ""}
        )
        await clear_message(session, MESSAGE_KEY)
        log.info("Log level back to %s; the elevated-level notice is cleared", current)


async def extend() -> datetime | None:
    if get_app_settings().log_level not in ELEVATED:
        return None
    deadline = utcnow() + EXTENSION
    async with session_scope() as session:
        await save_app_settings(session, {"log_level_expires_at": deadline.isoformat()})
        if _enforcement_scheduled():
            await clear_message(session, MESSAGE_KEY)
        else:
            await _raise_notice(session, deadline, expired=False)
    log.info(
        "Elevated log level extended for %d minutes", EXTENSION.total_seconds() // 60
    )
    return deadline


async def restore() -> str:
    settings = get_app_settings()
    if settings.log_level not in ELEVATED:
        return settings.log_level
    target = _restore_target()
    if settings.log_level_previous and settings.log_level_previous != target:
        log.warning(
            "Stored previous log level is not one to go back to (%r); using %s",
            settings.log_level_previous,
            target,
        )
    async with session_scope() as session:
        await save_host_settings({"log_level": target})
        await save_app_settings(
            session, {"log_level_expires_at": "", "log_level_previous": ""}
        )
        await clear_message(session, MESSAGE_KEY)
        await record_action(
            session,
            ActionType.LOG_LEVEL_RESTORED,
            detail={"level": target, "from": settings.log_level},
        )
    configure_logging()
    log.info("Log level restored to %s", target)
    return target


async def enforce() -> str | None:
    settings = get_app_settings()
    if settings.log_level not in ELEVATED:
        if settings.log_level_expires_at or settings.log_level_previous:
            async with session_scope() as session:
                await save_app_settings(
                    session, {"log_level_expires_at": "", "log_level_previous": ""}
                )
                await clear_message(session, MESSAGE_KEY)
        return None
    deadline = _parse(settings.log_level_expires_at)
    if deadline is None:
        async with session_scope() as session:
            await note_level_change(session, "", settings.log_level)
        return None
    if utcnow() < deadline - NOTICE_LEAD - CHECK_INTERVAL:
        async with session_scope() as session:
            if _enforcement_scheduled():
                await clear_message(session, MESSAGE_KEY)
            else:
                await _raise_notice(session, deadline, expired=False)
        return None
    if utcnow() < deadline:
        async with session_scope() as session:
            await _raise_notice(session, deadline, expired=False)
        return None
    async with session_scope() as session:
        ya_pregunto = await session.scalar(
            select(Message.id).where(
                Message.key == MESSAGE_KEY,
                Message.read_at.is_(None),
                Message.detail["expired"].as_boolean().is_(True),
            )
        )
        if ya_pregunto is None:
            await _raise_notice(session, deadline, expired=True)
    if ya_pregunto is None:
        return None
    return await restore()


def _enforcement_scheduled() -> bool:
    from app.core.config import get_settings
    from app.processes import p7_mantenimiento as p7

    nombre = p7.TASK_LOG_LEVEL
    permitidas = get_settings().scheduled_task_names
    admitida = not permitidas or nombre.lower() in permitidas
    return admitida and nombre not in get_app_settings().disabled_tasks


async def _raise_notice(
    session: AsyncSession, deadline: datetime, *, expired: bool
) -> None:
    settings = get_app_settings()
    await raise_message(
        session,
        MESSAGE_KEY,
        level=MessageLevel.WARNING if expired else MessageLevel.INFO,
        detection=expired,
        detail={
            "log_level": settings.log_level,
            "enforced": _enforcement_scheduled(),
            "previous": _restore_target(),
            "expires_at": deadline.isoformat(),
            "shows_at": (deadline - NOTICE_LEAD).isoformat(),
            "expired": expired,
            "lines_per_query": 11.5 if settings.log_level == "trace" else None,
        },
    )
