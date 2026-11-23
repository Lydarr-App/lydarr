from datetime import timedelta
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.settings_store import get_app_settings
from app.db.base import utcnow
from app.db.models import Task


async def task_freshness(session: AsyncSession) -> dict[str, Any]:
    horas = get_app_settings().reconcile_freshness_hours
    limite = utcnow() - timedelta(hours=horas)
    filas = {
        row.name: row
        for row in await session.scalars(
            select(Task).where(Task.name.in_(_FRESHNESS_TASKS.values()))
        )
    }

    def estado(nombre: str) -> dict[str, Any]:
        fila = filas.get(nombre)
        cuando = fila.last_finished_at if fila else None
        return {
            "at": cuando.isoformat() if cuando else None,
            "stale": cuando is None or cuando < limite,
            "status": fila.last_status if fila else None,
        }

    return {
        **{clave: estado(nombre) for clave, nombre in _FRESHNESS_TASKS.items()},
        "threshold_hours": horas,
    }


_FRESHNESS_TASKS = {
    "sync": "sync_lidarr",
    "disk_scan": "scan_library",
    "reconcile": "reconcile",
}
