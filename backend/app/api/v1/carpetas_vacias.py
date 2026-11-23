from typing import Any
from fastapi import APIRouter, HTTPException, status
from app.api.deps import Session
from app.db.base import RowId
from app.services import carpetas_vacias

router = APIRouter(tags=["empty-folders"])


@router.get("/empty-folders", summary="Empty folders found")
async def list_empty_folders(session: Session) -> dict[str, Any]:
    filas = await carpetas_vacias.pending(session)
    return {
        "items": [
            {
                "id": fila.id,
                "path": fila.path,
                "detected_at": fila.detected_at.isoformat(),
            }
            for fila in filas
        ],
        "total": len(filas),
        "lidarr_will_clean": await carpetas_vacias.lidarr_will_clean(),
    }


@router.delete("/empty-folders/{folder_id}", summary="Remove one empty folder")
async def remove_empty_folder(folder_id: RowId, session: Session) -> dict[str, Any]:
    try:
        ruta = await carpetas_vacias.remove(session, folder_id)
    except carpetas_vacias.EmptyFolderError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    await carpetas_vacias.report(session, detection=False)
    await session.commit()
    return {"removed": ruta}


@router.post("/empty-folders/remove-all", summary="Remove all empty folders")
async def remove_all_empty_folders(session: Session) -> dict[str, Any]:
    retiradas, fallidas, motivos = await carpetas_vacias.remove_all_pending(session)
    await carpetas_vacias.report(session, detection=False)
    await session.commit()
    return {"removed": retiradas, "skipped": fallidas, "reasons": motivos}
