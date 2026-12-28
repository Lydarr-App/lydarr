from __future__ import annotations
import asyncio
from typing import Any
from fastapi import APIRouter, HTTPException, status
from app.api.deps import Session
from app.api.descriptor import DescriptorResponse
from app.core.config import get_settings
from app.core.registro import get_logger
from app.db.enums import ActionType
from app.services import reinicio, respaldos
from app.services.historial import record_action

router = APIRouter(tags=["system"])
log = get_logger("Backup")
_NO_ESTA = "That backup is not in the backups folder."


@router.get("/system/backups", summary="The database backups")
async def list_backups() -> dict[str, Any]:
    items = await asyncio.to_thread(respaldos.list_backups)
    return {
        "folder": str(get_settings().backups_path),
        "can_restore": reinicio.supervisor() is not None,
        "last_restore": respaldos.last_restore(),
        "items": [
            {
                "name": r.name,
                "kind": r.kind,
                "version": r.version,
                "created": r.created.isoformat() if r.created else None,
                "size": r.size,
            }
            for r in items
        ],
    }


@router.get("/system/backups/{name}", summary="Download a backup")
async def download_backup(name: str) -> DescriptorResponse:
    try:
        fd = await asyncio.to_thread(respaldos.open_download, name)
    except respaldos.BackupNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NO_ESTA) from None
    except respaldos.BackupUnusable as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from None
    log.info("Backup %s was downloaded", name)
    return DescriptorResponse(fd, "application/octet-stream", filename=name)


@router.delete("/system/backups/{name}", summary="Delete a backup")
async def delete_backup(name: str, session: Session) -> dict[str, Any]:
    try:
        await asyncio.to_thread(respaldos.delete, name)
    except respaldos.BackupNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NO_ESTA) from None
    await record_action(session, ActionType.BACKUP_DELETED, detail={"backup": name})
    await session.commit()
    return {"deleted": name}


@router.post(
    "/system/backups/{name}/restore",
    summary="Restore a backup and restart",
    status_code=status.HTTP_202_ACCEPTED,
)
async def restore_backup(name: str) -> dict[str, Any]:
    quien = reinicio.supervisor()
    if quien is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Nothing would start Lydarr again here, and a restore is applied when it starts. Restore it by hand, as docs/updating.md explains.",
        )
    if reinicio.restart_requested():
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Lydarr is already restarting. Wait a moment and reload the page.",
        )
    try:
        await asyncio.to_thread(respaldos.request_restore, name)
    except respaldos.BackupNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NO_ESTA) from None
    except respaldos.BackupUnusable as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from None
    reinicio.restart_soon()
    return {"restoring": name, "supervisor": quien}
