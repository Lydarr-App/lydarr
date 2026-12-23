from __future__ import annotations
from dataclasses import asdict
from typing import Any
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from app.api.deps import Session
from app.api.v1 import audio as audio_api
from app.db.base import RowId
from app.db.models import File
from app.services import conversion

router = APIRouter(prefix="/playback", tags=["playback"])


class PedirCopia(BaseModel):
    force: bool = False


def _desconocido() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "Unknown file")


@router.post("/{file_id}", summary="Ask for a playable copy of a library file")
async def request_copy(
    file_id: RowId, session: Session, body: PedirCopia | None = None
) -> dict[str, Any]:
    item = await session.get(File, file_id)
    if item is None:
        raise _desconocido()
    if not item.audio_hash:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This file has not been scanned yet"
        )
    ruta, raiz = audio_api.library_path(item.path)
    try:
        estado = conversion.request(
            audio_hash=item.audio_hash,
            codec=item.codec,
            bitrate=item.bitrate,
            duration=item.duration_s,
            open_source=lambda: audio_api._abrir(ruta, raiz),
            force=bool(body and body.force),
        )
    except conversion.ColaLlena as error:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Too many files are being prepared for the browser; close another player",
        ) from error
    return asdict(estado)


@router.get("/leases/{lease}", summary="How a playable copy is going; renews it")
async def lease_status(lease: str) -> dict[str, Any]:
    estado = conversion.renew(lease)
    if estado is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown lease")
    return asdict(estado)


@router.delete(
    "/leases/{lease}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Done listening: the copy is deleted if nobody else has it",
)
async def release_lease(lease: str) -> None:
    await conversion.release(lease)
