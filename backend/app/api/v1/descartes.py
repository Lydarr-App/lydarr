import asyncio
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from app.api.deps import BATCH_MAX, Session, sort_column
from app.core.planificador import build_schedule
from app.core.settings_store import get_app_settings, save_recycle_enabled
from app.db.base import RowId
from app.db.enums import ON_DISK
from app.db.models import DiscardedFile, File
from app.processes import p7_mantenimiento as p7
from app.services import descartes
from app.services.lrc import LYRIC_SUFFIXES
from app.services.orden import sorted_unknown_last
from app.services.reciclaje import (
    RecycleError,
    bin_contents,
    recycle_enabled,
    recycle_roots,
)

router = APIRouter(tags=["discarded"])


@dataclass(frozen=True, slots=True)
class _Limpieza:
    enabled: bool
    plazo: int


def _la_limpieza() -> _Limpieza | None:
    madre, _cadencia = p7.SUBTASKS[p7.TASK_CLEAN_RECYCLE]
    settings = get_app_settings()
    for tarea in build_schedule():
        if tarea.name == madre:
            return _Limpieza(
                enabled=tarea.enabled
                and tarea.allowed_by_environment
                and (p7.TASK_CLEAN_RECYCLE not in settings.disabled_tasks),
                plazo=settings.recycle_retention_days,
            )
    return None


def _carpeta_de(ruta: str) -> str:
    for raiz in recycle_roots():
        try:
            relativa = Path(ruta).parent.relative_to(raiz)
        except ValueError:
            continue
        return "" if str(relativa) == "." else str(relativa)
    return str(Path(ruta).parent)


def _tipo(ruta: str, audio: frozenset[str]) -> str:
    extension = Path(ruta).suffix[1:].lower()
    if extension in LYRIC_SUFFIXES:
        return "lyric"
    return "audio" if extension in audio else "other"


_ORDENES: dict[str, Any] = {
    "name": lambda item: Path(item["path"]).name.lower(),
    "format": lambda item: Path(item["path"]).suffix.lower() or None,
    "origin": lambda item: (item["origin"] or "").lower() or None,
    "size": lambda item: item["size"],
    "when": lambda item: item["discarded_at"],
}


@router.get("/discarded", summary="The recycle bin")
async def list_discarded(
    session: Session, sort: str = "name", desc: bool = False
) -> dict[str, Any]:
    sort_column(sort, _ORDENES)
    limpieza = _la_limpieza()
    entradas = await descartes.listing(session)
    vacias = await descartes.empty_folders()
    audio = frozenset(get_app_settings().audio_extensions)
    tipos = Counter((_tipo(entrada.discarded_path, audio) for entrada in entradas))
    await session.commit()
    items = [
        {
            "id": entrada.id,
            "path": entrada.discarded_path,
            "origin": entrada.origin_path,
            "folder": _carpeta_de(entrada.discarded_path),
            "discarded_at": entrada.discarded_at,
            "size": entrada.size,
            "registered": entrada.registered,
            "kind": _tipo(entrada.discarded_path, audio),
        }
        for entrada in entradas
    ] + [
        {
            "id": None,
            "path": str(carpeta),
            "origin": None,
            "folder": _carpeta_de(str(carpeta / "_")),
            "discarded_at": None,
            "size": None,
            "registered": False,
            "empty_folder": True,
        }
        for carpeta in vacias
    ]
    return {
        "items": sorted_unknown_last(
            items, _ORDENES[sort], desc=desc, tiebreak=lambda item: item["path"].lower()
        ),
        "total": len(entradas),
        "total_bytes": sum((entrada.size or 0 for entrada in entradas)),
        "kinds": {tipo: tipos[tipo] for tipo in ("lyric", "audio", "other")},
        "retention_days": None
        if limpieza is None or not limpieza.enabled
        else limpieza.plazo,
    }


class RestoreRequest(BaseModel):
    ids: list[RowId] = Field(min_length=1, max_length=BATCH_MAX)


class DeleteRequest(BaseModel):
    ids: list[RowId] = Field(default_factory=list, max_length=BATCH_MAX)
    paths: list[str] = Field(default_factory=list, max_length=BATCH_MAX)


@router.post("/discarded/restore", summary="Restore files from the recycle bin")
async def restore_many(body: RestoreRequest, session: Session) -> dict[str, Any]:
    devueltos: list[dict[str, str]] = []
    rechazados: list[dict[str, str]] = []
    for entry_id in body.ids:
        try:
            destino = await descartes.restore(session, entry_id)
        except descartes.DiscardError as error:
            rechazados.append({"id": str(entry_id), "reason": str(error)})
            continue
        await session.commit()
        devueltos.append({"id": str(entry_id), "to": str(destino)})
    return {"restored": devueltos, "refused": rechazados}


@router.post("/discarded/delete", summary="Delete files from the recycle bin for good")
async def delete_many(body: DeleteRequest, session: Session) -> dict[str, Any]:
    borrados: list[str] = []
    rechazados: list[dict[str, str]] = []
    for entry_id in body.ids:
        try:
            await descartes.delete_forever(session, entry_id)
        except descartes.DiscardError as error:
            rechazados.append({"id": str(entry_id), "reason": str(error)})
            continue
        await session.commit()
        borrados.append(str(entry_id))
    for ruta in body.paths:
        try:
            await descartes.delete_path(session, ruta)
        except descartes.DiscardError as error:
            rechazados.append({"id": ruta, "reason": str(error)})
            continue
        await session.commit()
        borrados.append(ruta)
    return {"deleted": borrados, "refused": rechazados}


def _estado(contenido: Any) -> dict[str, Any]:
    return {
        "enabled": recycle_enabled(),
        "files": contenido.files,
        "folders": contenido.folders,
        "unreadable": list(contenido.unreadable),
        "bins": list(contenido.bins),
    }


async def _contenido(session: Any) -> Any:
    filas = list(await session.scalars(select(DiscardedFile.discarded_path)))
    musica = list(
        await session.scalars(select(File.path).where(File.status.in_(ON_DISK)))
    )
    return await asyncio.to_thread(bin_contents, filas, musica)


@router.get("/discarded/switch", summary="The recycle bin switch and its contents")
async def recycle_switch(session: Session) -> dict[str, Any]:
    return _estado(await _contenido(session))


class SwitchRequest(BaseModel):
    enabled: bool
    items: int | None = Field(default=None, ge=0)


@router.put("/discarded/switch", summary="Turn the recycle bin on or off")
async def set_recycle_switch(body: SwitchRequest, session: Session) -> dict[str, Any]:
    if body.enabled:
        await save_recycle_enabled(session, True)
        await session.commit()
        return _estado(await _contenido(session))
    contenido = await _contenido(session)
    if contenido.unreadable:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Lydarr will not empty {'; '.join(contenido.unreadable)}, so the recycle bin stays on.",
        )
    hay = contenido.files + contenido.folders
    if hay and body.items != hay:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"The recycle bin holds {contenido.files} files and {contenido.folders} folders, and turning it off deletes them. Check the count and confirm again.",
        )
    try:
        borrados = await descartes.turn_off_recycle_bin(session)
    except RecycleError as error:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"The recycle bin is off, but not everything in it could be deleted: {error}. Turn it on and off again to retry.",
        ) from error
    return {**_estado(await _contenido(session)), "deleted": borrados}
