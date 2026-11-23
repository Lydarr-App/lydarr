from __future__ import annotations
import asyncio
from pathlib import Path
from typing import Annotated, Any
from fastapi import APIRouter, HTTPException, Query, Response, status
from app.core import registro
from app.core.settings_store import get_app_settings
from app.services import nivel_elevado, presencia, tareas

router = APIRouter(prefix="/logs", tags=["logs"])


@router.post("/level/extend", summary="Keep the raised log level half an hour more")
async def extend_elevated_level() -> dict[str, Any]:
    deadline = await nivel_elevado.extend()
    if deadline is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The log level is not raised, so there is nothing to extend",
        )
    return {
        "log_level": get_app_settings().log_level,
        "expires_at": deadline.isoformat(),
    }


@router.post("/level/restore", summary="Go back to the normal log level now")
async def restore_operating_level() -> dict[str, Any]:
    return {"log_level": await nivel_elevado.restore()}


@router.get("", summary="Log files")
async def list_files() -> dict[str, Any]:
    settings = get_app_settings()
    files = await asyncio.to_thread(registro.list_log_files)
    return {
        "directory": str(registro.logs_dir()),
        "max_bytes": settings.log_max_bytes,
        "max_bytes_human": registro.human_size(settings.log_max_bytes),
        "backup_count": settings.log_backup_count,
        "level": settings.log_level,
        "levels": list(registro.SELECTABLE_LEVELS),
        "level_guide": registro.LEVEL_GUIDE,
        "elevated_minutes": int(nivel_elevado.GRACE.total_seconds() // 60),
        "quiet_every_minutes": int(tareas.CHATTY_INTERVAL.total_seconds() // 60),
        "items": files,
    }


@router.get("/{name}", summary="Read a log file")
async def read_file(
    name: str,
    level: Annotated[str | None, Query()] = None,
    grep: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int | None, Query(ge=1, le=5000)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    path = _resolve(name)
    if level is not None and level.strip().lower() not in registro.LEVELS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown level: {level}")
    size = get_app_settings().log_page_size if limit is None else limit
    return await asyncio.to_thread(
        registro.read_log, path, min_level=level, grep=grep, limit=size, offset=offset
    )


@router.get("/{name}/download", summary="Download a log file")
async def download_file(name: str) -> Response:
    path = _resolve(name)
    hay = presencia.presence(path)
    if hay is presencia.Presence.UNKNOWN:
        raise HTTPException(status.HTTP_409_CONFLICT, "The log file cannot be read")
    if hay is presencia.Presence.ABSENT:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The log file does not exist")
    content = await asyncio.to_thread(path.read_bytes)
    return Response(
        content=content,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.delete("/{name}", summary="Empty a log file")
async def clear_file(name: str) -> dict[str, Any]:
    path = _resolve(name)
    await asyncio.to_thread(registro.clear_log, path)
    registro.get_logger("Logs").info("Log file %s cleared from the interface", name)
    return {"cleared": name}


def _resolve(name: str) -> Path:
    try:
        return registro.resolve_log_file(name)
    except registro.LogFileError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(error)) from error
