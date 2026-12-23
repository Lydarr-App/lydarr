from __future__ import annotations
import asyncio
import errno
from pathlib import Path
from fastapi import APIRouter, HTTPException, status
from app.api.deps import Session
from app.api.descriptor import DescriptorResponse
from app.db.base import RowId
from app.db.models import File
from app.services import apertura, conversion
from app.services.rutas import PathValidationError, root_of, validate_within_root

router = APIRouter(prefix="/audio", tags=["audio"])
_MEDIA_TYPES = {
    ".mp3": "audio/mpeg",
    ".flac": "audio/flac",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".opus": "audio/ogg",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".aac": "audio/aac",
    ".wav": "audio/wav",
    ".wave": "audio/wav",
    ".mka": "audio/x-matroska",
    ".ape": "audio/x-ape",
    ".wma": "audio/x-ms-wma",
}


def _unknown() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "Unknown file")


class _Servible(Exception):
    pass


def _abrir(ruta: Path, raiz: str | None) -> int:
    try:
        return apertura.open_regular(ruta, within_root=True, root=raiz)
    except apertura.NotOpenable as error:
        raise _Servible from error


def library_path(path: str) -> tuple[Path, str | None]:
    raiz = root_of(path)
    try:
        return (validate_within_root(path), raiz)
    except PathValidationError as error:
        raise _unknown() from error


def _abrir_copia(ruta: Path) -> int:
    raiz = str(conversion.carpeta())
    return _abrir(validate_within_root(ruta, root=raiz), raiz)


@router.get("/{file_id}", summary="The audio of a library file, in ranges")
async def audio_stream(file_id: RowId, session: Session) -> DescriptorResponse:
    item = await session.get(File, file_id)
    if item is None:
        raise _unknown()
    copia = conversion.ready_copy(item.audio_hash)
    if copia is not None:
        try:
            fd = await asyncio.to_thread(_abrir_copia, copia[0])
        except (_Servible, PathValidationError, OSError) as error:
            raise _unknown() from error
        return DescriptorResponse(fd, copia[1])
    ruta, raiz = library_path(item.path)
    try:
        fd = await asyncio.to_thread(_abrir, ruta, raiz)
    except (_Servible, FileNotFoundError, IsADirectoryError, NotADirectoryError) as e:
        raise _unknown() from e
    except OSError as error:
        if error.errno == errno.ELOOP:
            raise _unknown() from error
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "That file cannot be read right now"
        ) from error
    tipo = _MEDIA_TYPES.get(Path(item.path).suffix.lower(), "application/octet-stream")
    return DescriptorResponse(fd, tipo)
