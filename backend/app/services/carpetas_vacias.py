from __future__ import annotations
import asyncio
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.registro import get_logger, named
from app.core.settings_store import get_app_settings
from app.db.base import utcnow
from app.db.enums import ActionType
from app.db.models import EmptyFolder
from app.services.historial import record_action
from app.services.lidarr_config import current as lidarr_config
from app.services.rutas import (
    PathValidationError,
    is_own_root,
    is_under,
    local_roots,
    path_key,
    root_of,
    root_unavailable,
    validate_within_root,
)

log = get_logger("EmptyFolders")


def _raices_resueltas() -> set[str]:
    return {path_key(Path(raiz).resolve()) for raiz in local_roots()}


MESSAGE_EMPTY_FOLDERS = "empty_folders_found"
_LISTED = 20
_MOTIVOS_EN_RESPUESTA = 5


class EmptyFolderError(Exception):
    pass


async def refresh(
    session: AsyncSession, found: list[Path], *, scope: Path
) -> tuple[int, int]:
    vistas = {path_key(ruta): ruta for ruta in found}
    filas = list(await session.scalars(select(EmptyFolder)))
    conocidas = {fila.path_lower: fila for fila in filas}
    recien = [ruta for clave, ruta in vistas.items() if clave not in conocidas]
    for ruta in recien:
        session.add(EmptyFolder(path=str(ruta), path_lower=path_key(ruta)))
    nuevas = len(recien)
    retiradas = 0
    alcance = path_key(scope)
    for clave, fila in conocidas.items():
        if clave in vistas:
            continue
        if not is_under(clave, alcance):
            continue
        await session.delete(fila)
        retiradas += 1
    if nuevas or retiradas:
        await session.flush()
    if nuevas:
        log.info(
            "%d empty folders found: %s", nuevas, named([str(ruta) for ruta in recien])
        )
    if retiradas:
        log.info("%d folders are no longer empty", retiradas)
    return (nuevas, retiradas)


async def listing(session: AsyncSession) -> list[EmptyFolder]:
    return list(
        await session.scalars(select(EmptyFolder).order_by(EmptyFolder.detected_at))
    )


async def lidarr_will_clean() -> bool:
    espejo = await lidarr_config()
    return bool(espejo and espejo.delete_empty_folders)


async def pending(session: AsyncSession) -> list[EmptyFolder]:
    filas = await listing(session)
    if not await lidarr_will_clean():
        return filas
    return [fila for fila in filas if is_own_root(fila.path)]


async def remove(
    session: AsyncSession, folder_id: int, *, automatic: bool = False
) -> str:
    fila = await session.get(EmptyFolder, folder_id)
    if fila is None:
        raise EmptyFolderError("That folder is not in the list any more")
    carpeta = Path(fila.path)
    try:
        resuelta = validate_within_root(carpeta)
    except PathValidationError as error:
        raise EmptyFolderError(str(error)) from error
    if path_key(resuelta) in _raices_resueltas():
        raise EmptyFolderError(f"{carpeta} is a root folder and is never removed")
    if await asyncio.to_thread(carpeta.is_symlink):
        raise EmptyFolderError(f"{carpeta} is a symlink, not a folder to remove")
    try:
        await asyncio.to_thread(resuelta.rmdir)
    except FileNotFoundError as error:
        raiz = root_of(resuelta)
        motivo = root_unavailable(raiz) if raiz else "its root folder is not declared"
        if motivo:
            log.warning("Not dropping the row for %s: %s", carpeta, motivo)
            raise EmptyFolderError(motivo) from error
        log.info("Folder already gone, dropping its row: %s", carpeta)
    except OSError as error:
        log.warning("Could not remove %r: %s", str(carpeta), error)
        motivo = error.strerror or type(error).__name__
        raise EmptyFolderError(f"{carpeta}: {motivo}") from error
    else:
        await record_action(
            session,
            ActionType.EMPTY_FOLDER_REMOVED,
            detail={
                "path": str(carpeta),
                "empty_since": fila.detected_at.isoformat(),
                "automatic": automatic,
            },
        )
        log.info("Removed empty folder %s", carpeta)
    await session.delete(fila)
    await session.flush()
    return str(carpeta)


async def report(session: AsyncSession, *, detection: bool = True) -> int:
    from app.services.mensajes import clear_message, raise_message

    filas = await pending(session)
    if not filas:
        await clear_message(session, MESSAGE_EMPTY_FOLDERS)
        return len(filas)
    from app.db.enums import MessageLevel

    await raise_message(
        session,
        MESSAGE_EMPTY_FOLDERS,
        level=MessageLevel.INFO,
        detail={
            "count": len(filas),
            "oldest_days": (utcnow() - filas[0].detected_at).days,
            "folders": [fila.path for fila in filas[:_LISTED]],
        },
        detection=detection,
    )
    log.info(
        "%d empty folders nobody is going to clean, the oldest %d days old",
        len(filas),
        (utcnow() - filas[0].detected_at).days,
    )
    return len(filas)


async def remove_all_pending(
    session: AsyncSession, *, scope: Path | None = None, automatic: bool = False
) -> tuple[int, int, list[str]]:
    retiradas = 0
    fallidas = 0
    motivos: list[str] = []
    alcance = path_key(scope) if scope is not None else None
    for fila in await pending(session):
        if alcance is not None:
            clave = path_key(fila.path)
            if not is_under(clave, alcance):
                continue
        try:
            await remove(session, fila.id, automatic=automatic)
        except EmptyFolderError as error:
            fallidas += 1
            if str(error) not in motivos:
                motivos.append(str(error))
        else:
            retiradas += 1
    if fallidas:
        log.info(
            "%d empty folders removed, %d could not be and stay on the list: %s",
            retiradas,
            fallidas,
            named(motivos),
        )
    if len(motivos) > _MOTIVOS_EN_RESPUESTA:
        sobran = len(motivos) - _MOTIVOS_EN_RESPUESTA
        motivos = [*motivos[:_MOTIVOS_EN_RESPUESTA], f"…and {sobran} more"]
    return (retiradas, fallidas, motivos)


async def remove_automatically(session: AsyncSession, *, scope: Path) -> int:
    if not get_app_settings().remove_empty_folders:
        return 0
    retiradas, _, _ = await remove_all_pending(session, scope=scope, automatic=True)
    if retiradas:
        log.info("%d empty folders removed automatically", retiradas)
    return retiradas
