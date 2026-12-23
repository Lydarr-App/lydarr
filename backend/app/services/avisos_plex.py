from __future__ import annotations
import asyncio
import os
from dataclasses import dataclass, field
from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from app.clients.plex import PlexClient, PlexError, PlexUnavailable
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings, is_windows_path
from app.db.base import utcnow
from app.db.enums import ActionType, FileStatus, RunStatus
from app.db.models import File, PlexPending
from app.db.session import session_scope
from app.services.historial import record_action
from app.services.rutas import local_roots, pair_for, path_key, translate_from_lidarr
from app.services.tareas import task_run

log = get_logger("PlexNotifier")
TASK_NAME = "notify_plex"
_NOMBRADAS = 20


def configured() -> bool:
    settings = get_app_settings()
    return bool(settings.plex_url and settings.plex_token and settings.plex_section_id)


def enabled() -> bool:
    return configured() and get_app_settings().plex_enabled


async def note_folder(session: object, audio_path: str) -> None:
    if not configured():
        return
    pares = get_app_settings().plex_path_mappings
    if pares:
        par = pair_for(audio_path, pares)
        if par is None or not par[1]:
            return
    carpeta = os.path.dirname(audio_path)
    clave = path_key(carpeta)
    ahora = utcnow()
    await session.execute(
        sqlite_insert(PlexPending)
        .values(folder=carpeta, folder_key=clave, created_at=ahora, updated_at=ahora)
        .on_conflict_do_update(
            index_elements=[PlexPending.folder_key], set_={"updated_at": ahora}
        )
    )


def request_notify(cambiadas: int) -> None:
    if not cambiadas or not enabled():
        return
    from app.core.planificador import get_scheduler

    get_scheduler().pedir_turno(TASK_NAME, motivo=f"{cambiadas} lyric file(s) changed")


def to_plex(path: str) -> str:
    pares = [par for par in get_app_settings().plex_path_mappings if par[1]]
    traducida = translate_from_lidarr(path, pairs=pares)
    return traducida.replace("/", "\\") if is_windows_path(traducida) else traducida


@dataclass
class NotifyResult:
    status: RunStatus = RunStatus.COMPLETE
    folders: int = 0
    albums: int = 0
    not_found: list[str] = field(default_factory=list)
    message: str | None = None


async def notify_plex() -> NotifyResult:
    async with task_run(TASK_NAME) as outcome:
        result = await _notify()
        outcome.report(
            result.status,
            result.message,
            folders=result.folders,
            albums=result.albums,
            not_found=len(result.not_found),
        )
    return result


async def _notify() -> NotifyResult:
    result = NotifyResult()
    if not configured():
        result.message = "Plex is not set up, so there is nobody to tell."
        return result
    if not get_app_settings().plex_enabled:
        result.message = "Plex is turned off; what changed waits until it is back on."
        return result
    async with session_scope() as session:
        pendientes = list(
            await session.scalars(select(PlexPending).order_by(PlexPending.id))
        )
    if not pendientes:
        result.message = "Nothing changed since Plex was last told."
        return result
    retraso = get_app_settings().plex_request_delay_ms / 1000
    avisados: set[str] = set()
    hechas: list[tuple[int, object]] = []
    try:
        async with PlexClient() as plex:
            for indice, fila in enumerate(pendientes):
                if indice:
                    await asyncio.sleep(retraso)
                archivo = await _un_archivo(fila.folder)
                album = await plex.album_of_file(to_plex(archivo)) if archivo else None
                if album is None:
                    result.not_found.append(fila.folder)
                elif album not in avisados:
                    await asyncio.sleep(retraso)
                    await plex.refresh_album(album)
                    avisados.add(album)
                hechas.append((fila.id, fila.updated_at))
    except PlexUnavailable as error:
        result.status = RunStatus.INCOMPLETE
        result.message = f"{error} The rest stays pending for the next run."
    except PlexError as error:
        result.status = RunStatus.FAILED
        result.message = str(error)
    result.folders = len(hechas)
    result.albums = len(avisados)
    async with session_scope() as session:
        for fila_id, leida in hechas:
            await session.execute(
                delete(PlexPending).where(
                    PlexPending.id == fila_id, PlexPending.updated_at == leida
                )
            )
        if hechas:
            await record_action(
                session,
                ActionType.PLEX_NOTIFIED,
                detail={
                    "albums": result.albums,
                    "folders": result.folders,
                    "not_found": len(result.not_found),
                    "not_found_folders": result.not_found[:_NOMBRADAS] or None,
                },
            )
    if result.message is None:
        result.message = f"Plex was told about {result.albums} album(s)."
    if result.status is RunStatus.COMPLETE:
        log.info(
            "Plex notified: %d album(s) from %d folder(s), %d not in Plex yet",
            result.albums,
            result.folders,
            len(result.not_found),
        )
    else:
        log.info(
            "Plex notify stopped: %d album(s) from %d folder(s) told before it, the rest waits for the next run",
            result.albums,
            result.folders,
        )
    return result


async def _un_archivo(carpeta: str) -> str | None:
    async with session_scope() as session:
        return await session.scalar(
            select(File.path)
            .where(
                File.path_lower.startswith(f"{path_key(carpeta)}/", autoescape=True),
                File.status == FileStatus.PRESENT,
            )
            .order_by(File.path)
            .limit(1)
        )


async def status(session: object) -> dict[str, object]:
    from sqlalchemy import func
    from app.clients.plex import CIRCUIT_NAME
    from app.core.circuito import get_circuit
    from app.db.models import ActionLog

    circuito = get_circuit(CIRCUIT_NAME)
    pendientes = await session.scalar(select(func.count()).select_from(PlexPending))
    ultimo = await session.scalar(
        select(ActionLog)
        .where(ActionLog.action == ActionType.PLEX_NOTIFIED)
        .order_by(ActionLog.id.desc())
        .limit(1)
    )
    detalle = ultimo.detail or {} if ultimo else {}
    return {
        "configured": configured(),
        "enabled": get_app_settings().plex_enabled,
        "answering": not circuito.known_down,
        "retry_in_s": round(circuito.seconds_until_probe)
        if circuito.known_down
        else None,
        "pending_folders": pendientes or 0,
        "last_notice": {
            "at": ultimo.occurred_at,
            "albums": detalle.get("albums", 0),
            "not_found": detalle.get("not_found", 0),
        }
        if ultimo
        else None,
    }


def suggested_pairs(plex_folders: list[str]) -> list[dict[str, str | None]]:
    guardados = get_app_settings().plex_path_mappings
    filas: list[dict[str, str | None]] = []
    for raiz in local_roots():
        par = pair_for(raiz, guardados) if guardados else None
        if par is not None and path_key(par[0].rstrip("/")) == path_key(raiz):
            filas.append({"local": raiz, "plex": par[1], "state": "saved"})
            continue
        nombre = os.path.basename(raiz.rstrip("/")).lower()
        propuesta = next(
            (
                carpeta
                for carpeta in plex_folders
                if os.path.basename(carpeta.rstrip("/")).lower() == nombre
            ),
            None,
        )
        filas.append(
            {
                "local": raiz,
                "plex": propuesta,
                "state": "suggested" if propuesta else "none",
            }
        )
    return filas
