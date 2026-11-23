from __future__ import annotations
import asyncio
import os
from pathlib import Path
from typing import Any
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from app.api.deps import Session
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings, save_app_settings
from app.db.models import LidarrRootFolder, Task
from app.processes import p1_sincronizacion
from app.services import lidarr_config, presencia, primera_partida
from app.services.pasadas import REFRESH_LOCKS
from app.services.rutas import path_key, touches_lydarr_data
from app.services.tareas import TaskBusy, lock_is_live_clause

log = get_logger("FirstRun")
router = APIRouter(tags=["setup"])
_PRIMERA: set[asyncio.Task[None]] = set()


@router.get("/setup", summary="What Lydarr still needs to work")
async def setup_status() -> dict[str, Any]:
    return primera_partida.status()


@router.post("/setup/close", summary="Close the setup assistant")
async def close_setup(session: Session) -> dict[str, Any]:
    await save_app_settings(session, {"setup_closed": True})
    await session.commit()
    return primera_partida.status()


class OnScreenMapping(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    lidarr_id: int = Field(alias="lidarrId")
    local_path: str = Field(alias="localPath")


class TestFoldersBody(BaseModel):
    mappings: list[OnScreenMapping] = []


@router.post("/setup/test-folders", summary="Read one file in each Lidarr root folder")
async def test_folders(body: TestFoldersBody | None = None) -> dict[str, Any]:
    filas = await lidarr_config.root_folders()
    en_pantalla = {m.lidarr_id: m.local_path for m in (body.mappings if body else [])}
    if body and len(en_pantalla) != len(body.mappings):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "mappings names the same root folder twice.",
        )
    guardados = {fila.lidarr_id: fila.path for fila in filas}
    en_pantalla = {
        lidarr_id: destino
        for lidarr_id, destino in en_pantalla.items()
        if guardados.get(lidarr_id) is None
        or path_key(destino.strip()) != path_key(guardados[lidarr_id])
    }
    vistas = [
        LidarrRootFolder(
            lidarr_id=fila.lidarr_id,
            name=fila.name,
            source_path=fila.source_path,
            path=fila.path,
        )
        for fila in filas
    ]
    sin_carpeta: dict[int, str] = {}
    for lidarr_id, destino in en_pantalla.items():
        problema = await lidarr_config.mapping_problem(vistas, lidarr_id, destino)
        if problema is not None and problema.kind != "missing":
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problema.reason)
        if problema is not None:
            sin_carpeta[lidarr_id] = problema.reason
        vista = next((v for v in vistas if v.lidarr_id == lidarr_id))
        vista.path = destino.strip()
    plazo = get_app_settings().disk_space_timeout_s
    raices = []
    for fila in vistas:
        de_pantalla = fila.lidarr_id in en_pantalla
        base = {"lidarrPath": fila.source_path, "localPath": fila.path, "file": None}
        if fila.lidarr_id in sin_carpeta:
            raices.append(
                {**base, "readable": False, "error": sin_carpeta[fila.lidarr_id]}
            )
            continue
        if fila.path is not None and touches_lydarr_data(fila.path):
            raices.append(
                {
                    **base,
                    "readable": False,
                    "error": "This folder overlaps Lydarr's own data, so it is not used.",
                }
            )
            continue
        if fila.path is None:
            raices.append(
                {
                    **base,
                    "localPath": None,
                    "readable": False,
                    "error": "Lydarr does not know where this folder is yet: choose where it is in its row.",
                }
            )
            continue
        try:
            leido = await asyncio.wait_for(
                asyncio.shield(_lectura_en_curso(fila.path)), timeout=plazo
            )
        except TimeoutError:
            leido = (None, "The folder did not answer in time.")
        archivo, error = leido
        raices.append(
            {
                **base,
                "readable": error is None,
                "file": None if de_pantalla else archivo,
                "error": error,
            }
        )
    return {"roots": raices}


_EN_CURSO: dict[str, asyncio.Future[tuple[str | None, str | None]]] = {}


def _lectura_en_curso(ruta: str) -> asyncio.Future[tuple[str | None, str | None]]:
    en_curso = _EN_CURSO.get(ruta)
    if en_curso is None or en_curso.done():
        en_curso = asyncio.ensure_future(asyncio.to_thread(_leer_uno, Path(ruta)))
        _EN_CURSO[ruta] = en_curso
    return en_curso


def _leer_uno(raiz: Path) -> tuple[str | None, str | None]:
    hay = presencia.presence(raiz)
    if hay is presencia.Presence.UNKNOWN:
        return (None, "The folder cannot be read in this container.")
    if hay is not presencia.Presence.DIR:
        return (None, "The folder does not exist in this container.")
    extensiones = {f".{extension}" for extension in get_app_settings().audio_extensions}
    ilegibles: list[OSError] = []
    for carpeta, _subcarpetas, archivos in os.walk(raiz, onerror=ilegibles.append):
        for nombre in sorted(archivos):
            if os.path.splitext(nombre)[1].lower() not in extensiones:
                continue
            ruta = Path(carpeta) / nombre
            try:
                with ruta.open("rb") as abierto:
                    abierto.read(4096)
            except OSError as error:
                return (
                    str(ruta.relative_to(raiz)),
                    f"A file could not be read: {type(error).__name__}.",
                )
            return (str(ruta.relative_to(raiz)), None)
    if ilegibles:
        return (
            None,
            f"A folder could not be listed: {type(ilegibles[0]).__name__}. Check the permissions of the mount.",
        )
    return (None, "No audio file was found in this folder.")


@router.post(
    "/setup/first-run",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start the first sync and scan",
)
async def first_run(session: Session) -> dict[str, Any]:
    if primera_partida.pending():
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Lydarr still needs the Lidarr connection and your music before it can start.",
        )
    if any((not tarea.done() for tarea in _PRIMERA)):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "The first sync and scan are already running."
        )
    ocupada = await session.scalar(
        select(Task.name)
        .where(Task.name.in_(REFRESH_LOCKS), lock_is_live_clause())
        .limit(1)
    )
    if ocupada is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "A sync, a scan or a lyrics pass is running right now, so the first sync and scan cannot start. Try again when it finishes.",
        )
    tarea = asyncio.create_task(_primera_pasada())
    _PRIMERA.add(tarea)
    tarea.add_done_callback(_PRIMERA.discard)
    return {"started": True}


async def _primera_pasada() -> None:
    from app.services.pasadas import refresh_pass
    from app.services.reciclaje import ensure_recycle_folders

    try:
        await asyncio.to_thread(ensure_recycle_folders)
    except Exception:
        log.exception("Could not create the recycle bins")
    try:
        await refresh_pass(
            p1_sincronizacion.sync_catalog, folder=None, what="the first sync and scan"
        )
        if primera_partida.first_pass_done():
            from app.core.planificador import get_scheduler
            from app.processes import p7_mantenimiento as p7

            get_scheduler().pedir_turno(
                p7.TASK_UPDATE_CHECK, motivo="the first sync and scan finished"
            )
    except TaskBusy as error:
        log.warning("The first sync and scan could not start: %s", error)
    except Exception:
        log.exception("The first sync and scan failed")
