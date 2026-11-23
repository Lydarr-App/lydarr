from __future__ import annotations
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.settings_store import get_app_settings
from app.db.enums import MessageLevel
from app.services.mensajes import clear_message, raise_message

MESSAGE_TRUSTED_HOSTS_EMPTY = "trusted_hosts_empty"
MESSAGE_TRUSTED_HOSTS_DROPPED = "trusted_hosts_dropped"


async def report_trusted_hosts(session: AsyncSession) -> None:
    nombres = [nombre for nombre in get_app_settings().trusted_hosts if nombre.strip()]
    if nombres:
        await clear_message(session, MESSAGE_TRUSTED_HOSTS_EMPTY)
    else:
        await raise_message(
            session,
            MESSAGE_TRUSTED_HOSTS_EMPTY,
            level=MessageLevel.WARNING,
            detection=False,
        )
