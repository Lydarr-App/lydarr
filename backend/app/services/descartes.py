from __future__ import annotations
import asyncio
import os
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings
from app.db.base import in_values, utcnow
from app.db.enums import ActionType, DiscardReason, EntityType, FileStatus
from app.db.models import DiscardedFile, File, Track
from app.services import presencia
from app.services.historial import record_action
from app.services.presencia import Presence, presence
from app.services.reciclaje import (
    RecycleError,
    discard_file,
    empty_bins,
    is_the_marker,
    recycle_enabled,
    recycle_names,
    recycle_root,
    recycle_roots,
)
from app.services.rutas import (
    MovedButUnverified,
    PathValidationError,
    comparable_forms,
    move_verified,
    own_roots,
    own_roots_apart,
    path_key,
    path_root_unavailable,
    root_of,
    root_unavailable,
    validate_within_root,
)

log = get_logger("Discards")


class DiscardError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Entry:
    id: int | None
    discarded_path: str
    origin_path: str | None
    discarded_at: str | None
    size: int | None
    registered: bool
    reason: str | None = None


async def record(
    session: AsyncSession,
    *,
    origin: str | os.PathLike[str],
    destination: str | os.PathLike[str],
    reason: DiscardReason,
    file_id: int | None = None,
) -> DiscardedFile:
    target = Path(destination)
    try:
        size = target.stat().st_size
    except OSError:
        size = None
    clave = path_key(target)
    anterior = await session.scalar(
        select(DiscardedFile).where(DiscardedFile.discarded_path_lower == clave)
    )
    if anterior is not None:
        log.info(
            "Dropping the old discard record for %s: the name was free on disk, so its file was already gone",
            target,
        )
        await session.delete(anterior)
        await session.flush()
    fila = DiscardedFile(
        origin_path=str(origin),
        discarded_path=str(target),
        discarded_path_lower=clave,
        file_id=file_id,
        size=size,
        reason=reason,
    )
    session.add(fila)
    await session.flush()
    return fila


async def listing(session: AsyncSession) -> list[Entry]:
    filas = list(await session.scalars(select(DiscardedFile)))
    en_disco, caidas = await _files_on_disk()
    entradas: list[Entry] = []
    registradas: set[str] = set()
    huerfanas: list[DiscardedFile] = []
    comprobadas: set[str] = set()
    for fila in filas:
        clave = fila.discarded_path_lower
        hay = await asyncio.to_thread(_presence, Path(fila.discarded_path))
        if hay is Presence.UNKNOWN:
            continue
        if hay is not Presence.FILE:
            raiz_fila = root_of(fila.discarded_path)
            if raiz_fila in caidas:
                continue
            if raiz_fila is not None and raiz_fila not in comprobadas:
                comprobadas.add(raiz_fila)
                if await asyncio.to_thread(root_unavailable, raiz_fila) is not None:
                    caidas.add(raiz_fila)
                    continue
            huerfanas.append(fila)
            continue
        registradas.add(clave)
        entradas.append(
            Entry(
                id=fila.id,
                discarded_path=fila.discarded_path,
                origin_path=fila.origin_path,
                discarded_at=fila.discarded_at.isoformat(),
                size=fila.size,
                registered=True,
                reason=fila.reason.value if fila.reason else None,
            )
        )
    for clave, ruta in sorted(en_disco.items()):
        if clave in registradas:
            continue
        entradas.append(
            Entry(
                id=None,
                discarded_path=str(ruta),
                origin_path=None,
                discarded_at=None,
                size=_size_of(ruta),
                registered=False,
            )
        )
    if huerfanas:
        for fila in huerfanas:
            log.info(
                "Discard record dropped, its file is no longer there: %s",
                fila.discarded_path,
            )
            await session.delete(fila)
    entradas.sort(key=lambda item: item.discarded_path)
    return entradas


async def restore(session: AsyncSession, entry_id: int) -> Path:
    fila = await session.get(DiscardedFile, entry_id)
    if fila is None:
        raise DiscardError("That discarded file is not in the tray any more")
    origen = Path(fila.origin_path)
    apartado = Path(fila.discarded_path)
    en_bandeja = _presence(apartado)
    if en_bandeja is Presence.UNKNOWN:
        raise DiscardError(f"{apartado} cannot be read right now")
    if en_bandeja is not Presence.FILE:
        raise DiscardError(f"{apartado} is not there any more")
    en_origen = _presence(origen)
    if en_origen is Presence.UNKNOWN:
        raise DiscardError(f"{origen} cannot be read right now")
    if en_origen.exists:
        raise DiscardError(
            f"{origen} already exists. Move or rename it first: restoring on top of it would destroy the file that is there now."
        )
    _within_a_root(origen)
    if await _root_is_down(fila.origin_path):
        raise DiscardError(f"The root folder of {origen} is not available right now")
    origen.parent.mkdir(parents=True, exist_ok=True)
    try:
        move_verified(apartado, origen)
    except MovedButUnverified as error:
        log.warning("Restored %r but could not confirm it: %s", str(apartado), error)
    except (OSError, PathValidationError) as error:
        log.error("Could not restore %r: %s", str(apartado), error)
        raise DiscardError(str(error)) from error
    await asyncio.to_thread(_retirar_las_que_quedan_vacias, apartado.parent)
    await record_action(
        session,
        ActionType.DISCARD_RESTORED,
        entity_type=EntityType.FILE,
        entity_id=fila.file_id,
        detail={"from": str(apartado), "to": str(origen)},
    )
    await session.delete(fila)
    log.info("Restored %s to %s", apartado, origen)
    return origen


async def delete_forever(session: AsyncSession, entry_id: int) -> str:
    fila = await session.get(DiscardedFile, entry_id)
    if fila is None:
        raise DiscardError("That discarded file is not in the tray any more")
    apartado = Path(fila.discarded_path)
    _within_a_root(apartado)
    _dentro_de_la_bandeja(apartado)
    hay = _presence(apartado)
    if hay is Presence.UNKNOWN:
        raise DiscardError(f"{apartado} cannot be read right now")
    if hay in (Presence.DIR, Presence.OTHER):
        raise DiscardError(f"{apartado} is not a regular file")
    if hay is Presence.FILE:
        try:
            apartado.unlink()
        except OSError as error:
            log.error("Could not delete %r: %s", str(apartado), error)
            raise DiscardError(str(error)) from error
        await asyncio.to_thread(_retirar_las_que_quedan_vacias, apartado.parent)
    elif await _root_is_down(fila.discarded_path):
        raise DiscardError(f"The root folder of {apartado} is not available right now")
    elif (
        bandeja := (await asyncio.to_thread(_presence, apartado.parent))
    ) is Presence.UNKNOWN:
        raise DiscardError(f"The recycle bin folder of {apartado} cannot be read")
    elif bandeja is Presence.ABSENT:
        raise DiscardError(f"The recycle bin folder of {apartado} is not there")
    await record_action(
        session,
        ActionType.DISCARD_DELETED,
        entity_type=EntityType.FILE,
        entity_id=fila.file_id,
        detail={"path": str(apartado), "origin": fila.origin_path},
    )
    await session.delete(fila)
    log.warning("Deleted for good: %s (came from %s)", apartado, fila.origin_path)
    return fila.origin_path


async def delete_unregistered(session: AsyncSession, ruta: str) -> None:
    apartado = Path(ruta)
    _within_a_root(apartado)
    if not await asyncio.to_thread(_archivo_de_la_bandeja, apartado):
        log.error("Refusing to delete %r: it is not inside the recycle bin", ruta)
        raise DiscardError(f"{apartado} is not inside the recycle bin")
    con_fila = await session.scalar(
        select(DiscardedFile).where(
            DiscardedFile.discarded_path_lower == path_key(apartado)
        )
    )
    if con_fila is not None:
        raise DiscardError(f"{apartado} is a registered discard; delete it by id")
    hay = _presence(apartado)
    if hay is Presence.UNKNOWN:
        raise DiscardError(f"{apartado} cannot be read right now")
    if hay is not Presence.FILE:
        raise DiscardError(f"{apartado} is not a regular file")
    try:
        apartado.unlink()
    except OSError as error:
        log.error("Could not delete %r: %s", str(apartado), error)
        raise DiscardError(str(error)) from error
    await asyncio.to_thread(_retirar_las_que_quedan_vacias, apartado.parent)
    await record_action(
        session,
        ActionType.DISCARD_DELETED,
        entity_type=EntityType.FILE,
        entity_id=None,
        detail={"path": str(apartado), "origin": None, "unregistered": True},
    )
    log.warning("Deleted for good: %s (it was not registered)", apartado)


def _archivo_de_la_bandeja(archivo: Path) -> bool:
    padre = Path(os.path.realpath(archivo.parent))
    return any(
        (padre == raiz or padre.is_relative_to(raiz) for raiz in _papeleras_resueltas())
    )


def _papeleras_resueltas() -> list[Path]:
    return [Path(os.path.realpath(papelera)) for papelera in recycle_roots()]


def _dentro_estricto_de_la_bandeja(carpeta: Path) -> bool:
    resuelta = Path(os.path.realpath(carpeta))
    return any(
        (
            resuelta != raiz and resuelta.is_relative_to(raiz)
            for raiz in _papeleras_resueltas()
        )
    )


def _sin_nada_dentro(carpeta: Path) -> bool:
    if presence(carpeta) is not Presence.DIR:
        return False
    ilegible: list[OSError] = []
    for actual, carpetas, archivos in os.walk(carpeta, onerror=ilegible.append):
        if archivos:
            return False
        if any((os.path.islink(os.path.join(actual, nombre)) for nombre in carpetas)):
            return False
    return not ilegible


def _retirar_arbol_vacio(carpeta: Path) -> None:
    for actual, _carpetas, _archivos in os.walk(carpeta, topdown=False):
        Path(actual).rmdir()


def _retirar_las_que_quedan_vacias(desde: Path) -> None:
    carpeta = desde
    while _dentro_estricto_de_la_bandeja(carpeta) and _sin_nada_dentro(carpeta):
        try:
            _retirar_arbol_vacio(carpeta)
        except OSError as error:
            log.warning("Could not remove the empty folder %s: %s", carpeta, error)
            return
        log.info("Removed the empty recycle bin folder %s", carpeta)
        carpeta = carpeta.parent


def _carpetas_vacias_de_la_bandeja() -> list[Path]:
    vacias = [
        Path(actual)
        for raiz in recycle_roots()
        for actual, _carpetas, _archivos in os.walk(raiz)
        if Path(actual) != raiz and _sin_nada_dentro(Path(actual))
    ]
    conjunto = set(vacias)
    return sorted((carpeta for carpeta in vacias if carpeta.parent not in conjunto))


async def empty_folders() -> list[Path]:
    return await asyncio.to_thread(_carpetas_vacias_de_la_bandeja)


async def delete_path(session: AsyncSession, ruta: str) -> None:
    objetivo = Path(ruta)
    try:
        es_carpeta = await asyncio.to_thread(presencia.is_dir, objetivo)
    except OSError as error:
        raise DiscardError(f"{objetivo} cannot be read right now") from error
    if es_carpeta:
        await delete_empty_folder(session, ruta)
    else:
        await delete_unregistered(session, ruta)


async def delete_empty_folder(session: AsyncSession, ruta: str) -> None:
    carpeta = Path(ruta)
    _within_a_root(carpeta)
    _dentro_de_la_bandeja(carpeta)
    if not await asyncio.to_thread(_dentro_estricto_de_la_bandeja, carpeta):
        raise DiscardError(f"{carpeta} is not a folder inside the recycle bin")
    if not await asyncio.to_thread(_sin_nada_dentro, carpeta):
        raise DiscardError(f"{carpeta} is not an empty folder")
    try:
        await asyncio.to_thread(_retirar_arbol_vacio, carpeta)
    except OSError as error:
        log.error("Could not delete the folder %r: %s", str(carpeta), error)
        raise DiscardError(str(error)) from error
    await asyncio.to_thread(_retirar_las_que_quedan_vacias, carpeta.parent)
    await record_action(
        session,
        ActionType.EMPTY_FOLDER_REMOVED,
        entity_type=EntityType.FILE,
        entity_id=None,
        detail={"path": str(carpeta), "automatic": False, "recycle_bin": True},
    )
    log.warning("Deleted the empty recycle bin folder %s", carpeta)


async def overdue(session: AsyncSession) -> list[DiscardedFile]:
    corte = utcnow() - timedelta(days=get_app_settings().discarded_notice_days)
    return list(
        await session.scalars(
            select(DiscardedFile)
            .where(DiscardedFile.discarded_at < corte)
            .order_by(DiscardedFile.discarded_at)
        )
    )


def _dentro_de_la_bandeja(target: Path) -> None:
    partes = {parte.lower() for parte in target.parts}
    if not partes & recycle_names():
        log.error(
            "Refusing to delete %r: it is not inside the recycle bin", str(target)
        )
        raise DiscardError(f"{target} is not inside the recycle bin")


def _within_a_root(target: Path) -> None:
    try:
        validate_within_root(target)
    except PathValidationError as error:
        raise DiscardError(str(error)) from error


async def _root_is_down(path: str) -> bool:
    return await asyncio.to_thread(path_root_unavailable, path) is not None


def _presence(target: Path) -> Presence:
    hay = presence(target)
    if hay is Presence.UNKNOWN:
        log.warning("Cannot tell whether %r is there", str(target))
    return hay


def _size_of(target: Path) -> int | None:
    try:
        return target.stat().st_size
    except OSError:
        return None


async def _files_on_disk() -> tuple[dict[str, Path], set[str]]:
    return await asyncio.to_thread(_walk_discard_folders)


def _walk_discard_folders() -> tuple[dict[str, Path], set[str]]:
    encontrados: dict[str, Path] = {}
    caidas: set[str] = set()
    for carpeta in recycle_roots():
        raiz = root_of(carpeta) or str(carpeta.parent)
        if root_unavailable(raiz) is not None:
            caidas.add(raiz)
            continue
        _recorrer_papelera(carpeta, encontrados)
    return (encontrados, caidas)


def _recorrer_papelera(carpeta: Path, encontrados: dict[str, Path]) -> None:
    for actual, _dirs, archivos in os.walk(carpeta):
        for nombre in archivos:
            ruta = Path(actual) / nombre
            if is_the_marker(ruta, carpeta):
                continue
            if _presence(ruta) is Presence.FILE:
                encontrados[path_key(ruta)] = ruta


async def collection_unavailable(session: AsyncSession) -> str | None:
    raiz = collection_root()
    if raiz is None:
        return None
    if not await asyncio.to_thread(_coleccion_aparte, raiz):
        return "it overlaps one of Lidarr's root folders or the folders where Lydarr keeps its own data. Declare your own music folder beside them, not inside or around them"
    motivo = await asyncio.to_thread(root_unavailable, raiz, empty_is_down=False)
    if motivo is not None:
        return motivo
    if not await asyncio.to_thread(_carpeta_vacia, raiz):
        return None
    prefijo = f"{path_key(raiz)}/"
    presentes = await session.scalar(
        select(func.count())
        .select_from(File)
        .where(
            File.path_lower.startswith(prefijo, autoescape=True),
            File.status == FileStatus.PRESENT,
        )
    )
    if presentes:
        return f"it is empty but Lydarr knows of {presentes} files in it, which usually means the mount is down"
    apartados = await session.scalar(
        select(func.count())
        .select_from(DiscardedFile)
        .where(DiscardedFile.discarded_path_lower.startswith(prefijo, autoescape=True))
    )
    if apartados:
        return f"it is empty but its recycle bin holds {apartados} files, which usually means the mount is down"
    return None


def _coleccion_aparte(raiz: str) -> bool:
    return path_key(raiz) in {path_key(propia) for propia in own_roots_apart()}


def collection_root() -> str | None:
    propias = own_roots()
    return propias[0] if propias else None


def _carpeta_vacia(folder: str) -> bool:
    try:
        return not any(Path(folder).iterdir())
    except OSError:
        return False


_BORRADO = {
    ActionType.FILE_RECYCLED: ActionType.FILE_DELETED,
    ActionType.LRC_RECYCLED: ActionType.LRC_DELETED,
}


async def set_aside_unknown(
    session: AsyncSession,
    ruta: Path,
    *,
    unattended: bool = False,
    action: ActionType | None,
    reason: DiscardReason,
) -> dict[str, Any]:
    formas = await asyncio.to_thread(comparable_forms, ruta)
    nombrado = await session.scalar(
        select(Track.id).where(in_values(Track.lidarr_file_path_lower, formas)).limit(1)
    )
    if nombrado is not None:
        log.warning("Not setting aside %s: Lidarr lists it as one of its files", ruta)
        return {"path": str(ruta), "refused": "lidarr_manages_it"}
    raiz_del_archivo = await asyncio.to_thread(root_of, str(ruta))
    papelera = await asyncio.to_thread(recycle_root, raiz_del_archivo)
    destino_raiz = str(papelera.parent)
    if not recycle_enabled():
        motivo = None
    elif unattended:
        motivo = await asyncio.to_thread(root_unavailable, destino_raiz)
    elif collection_root() is not None:
        motivo = await collection_unavailable(session)
    else:
        motivo = await asyncio.to_thread(root_unavailable, destino_raiz)
    if motivo is not None:
        log.error("Not setting aside %s: the recycle bin's root %s", ruta, motivo)
        return {"path": str(ruta), "refused": "recycle_root_down"}
    try:
        destino = (await asyncio.to_thread(discard_file, ruta)).to
    except RecycleError as error:
        if error.destination is None:
            log.error("Could not set aside %s: %s", ruta, error)
            return {"path": str(ruta), "refused": "move_failed"}
        destino = Path(error.destination)
        log.warning("Set aside but not verified: %s (%s)", ruta, error)
    if destino is None:
        if action is not None:
            await record_action(
                session, _BORRADO.get(action, action), detail={"path": str(ruta)}
            )
        await session.commit()
        log.info("Deleted something Lydarr did not know: %s", ruta)
        return {"path": str(ruta), "deleted": True}
    await record(session, origin=str(ruta), destination=destino, reason=reason)
    if action is not None:
        await record_action(
            session, action, detail={"from": str(ruta), "to": str(destino)}
        )
    await session.commit()
    log.info("Set aside something Lydarr did not know: %s -> %s", ruta, destino)
    return {"path": str(ruta), "to": str(destino)}


async def turn_off_recycle_bin(session: AsyncSession) -> int:
    from app.core.settings_store import save_recycle_enabled

    await save_recycle_enabled(session, False)
    await session.commit()
    borrados = await asyncio.to_thread(empty_bins)
    for papelera in recycle_roots():
        prefijo = str(papelera).lower() + os.sep
        await session.execute(
            delete(DiscardedFile).where(
                DiscardedFile.discarded_path_lower.startswith(prefijo, autoescape=True)
            )
        )
    await record_action(
        session, ActionType.RECYCLE_BIN_TURNED_OFF, detail={"deleted": borrados}
    )
    await session.commit()
    log.warning("Recycle bin turned off: %d files deleted for good", borrados)
    return borrados


def bin_retention_days() -> int | None:
    from app.core.planificador import build_schedule
    from app.processes import p7_mantenimiento as p7

    madre, _cadencia = p7.SUBTASKS[p7.TASK_CLEAN_RECYCLE]
    settings = get_app_settings()
    for tarea in build_schedule():
        if tarea.name == madre:
            corre = (
                tarea.enabled
                and tarea.allowed_by_environment
                and (p7.TASK_CLEAN_RECYCLE not in settings.disabled_tasks)
            )
            return settings.recycle_retention_days if corre else None
    return None
