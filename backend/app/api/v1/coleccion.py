import asyncio
import os
import re
from contextlib import suppress
from datetime import timedelta
from pathlib import Path
from string import Formatter
from typing import Annotated, Any
from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import (
    BATCH_MAX,
    Pagination,
    Session,
    page_head,
    presence_or_409,
    sort_column,
)
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings
from app.db.base import RowId, in_values, utcnow
from app.db.enums import (
    ON_DISK,
    ActionType,
    CatalogStatus,
    DiscardReason,
    EntityType,
    FileStatus,
    coverage_bucket,
)
from app.db.models import File, FileLyrics, Lyrics, Task, Track
from app.processes import p2_escaneo
from app.processes.p6_escritura import TASK_EMBEDDED
from app.services import comparar_lrc, descartes, etiquetas, presencia
from app.services.audio import classify_badge, quality_sort_key
from app.services.filtro_texto import (
    INITIAL_PATTERN,
    every_word_in,
    initial_is,
    initial_of,
    search_words,
)
from app.services.frescura import task_freshness
from app.services.historial import record_action
from app.services.lrc import lyric_file_for, lyric_paths_for
from app.services.no_catalogados import reason_sort_key, uncataloged_reasons
from app.services.orden import sorted_unknown_last
from app.services.reciclaje import (
    RecycleError,
    discard_file,
    is_marked,
    recycle_bin_name,
    recycle_enabled,
    recycle_root,
    set_aside_words,
)
from app.services.rutas import (
    MovedButUnverified,
    PathValidationError,
    comparable_forms,
    is_own_root,
    is_under,
    lidarr_root_within,
    local_roots,
    move_verified,
    own_roots,
    path_key,
    validate_within_root,
)
from app.services.tareas import TaskBusy, lock_is_live

log = get_logger("Collection")
router = APIRouter(tags=["collection"])


class MoveRequest(BaseModel):
    ids: list[RowId] = Field(min_length=1, max_length=BATCH_MAX)
    folder: str = Field(default="", max_length=200)


def _collection_root() -> str:
    raiz = descartes.collection_root()
    if raiz is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "No collection folder is configured. Set one in Settings → Library before moving files into your collection.",
        )
    return raiz


def _mkdirp(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)


_NOMBRE_MAX_BYTES = 255


def _rechazar_si_no_es_un_nombre(valor: str) -> str | None:
    if any((ord(letra) < 32 or ord(letra) == 127 for letra in valor)):
        return "That name has control characters in it. Use a plain name."
    if len(valor.encode("utf-8")) > _NOMBRE_MAX_BYTES:
        return "That name is too long for the file system, which counts bytes and not characters. Use a shorter one."
    return None


def _destination(item: File, folder: str) -> Path:
    limpio = folder.strip().strip("/")
    if limpio and (limpio != Path(limpio).name or limpio in {".", ".."}):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "The folder must be a single name, not a path."
        )
    malo = _rechazar_si_no_es_un_nombre(limpio)
    if malo is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, malo)
    base = Path(_collection_root())
    nombre = Path(item.path).name
    return base / limpio / nombre if limpio else base / nombre


def _own_prefixes() -> list[str]:
    return [f"{path_key(raiz)}/" for raiz in own_roots()]


@router.get("/collection/tree", summary="Folder tree of My Own Collection, with counts")
async def collection_tree(session: Session) -> dict[str, Any]:
    propias = _own_prefixes()
    presentes = (File.status.in_(ON_DISK),)
    if propias:
        dentro = or_(
            *[File.path_lower.startswith(raiz, autoescape=True) for raiz in propias]
        )
        en_coleccion = await session.scalar(
            select(func.count()).select_from(File).where(*presentes, dentro)
        )
        pendientes = await session.scalar(
            select(func.count())
            .select_from(File)
            .where(
                *presentes, File.catalog_status == CatalogStatus.UNCATALOGED, ~dentro
            )
        )
    else:
        en_coleccion = 0
        pendientes = await session.scalar(
            select(func.count())
            .select_from(File)
            .where(*presentes, File.catalog_status == CatalogStatus.UNCATALOGED)
        )
    entradas = await descartes.listing(session)
    await session.commit()
    carpetas = await _collection_folders(session) if propias else []
    letras = sum(
        (1 for entrada in entradas if entrada.discarded_path.lower().endswith(".lrc"))
    )
    return {
        "root": str(recycle_root().parent) if propias else None,
        "bin_name": recycle_bin_name(),
        "states": {
            "review": pendientes or 0,
            "collection": en_coleccion or 0,
            "bin": len(entradas),
        },
        "bin_kinds": {"audio": len(entradas) - letras, "lyrics": letras},
        "folders": carpetas,
        "freshness": await task_freshness(session),
    }


async def _collection_folders(session: AsyncSession) -> list[dict[str, Any]]:
    papelera = recycle_bin_name().lower()
    propias = own_roots()

    def _mirar() -> list[str]:
        vistos: list[str] = []
        for propia in propias:
            try:
                vistos.extend(
                    (
                        hijo.name
                        for hijo in Path(propia).iterdir()
                        if presencia.is_dir(hijo)
                        and hijo.name.lower() != papelera
                        and (not is_marked(hijo))
                    )
                )
            except OSError:
                continue
        return vistos

    encontrados = await asyncio.to_thread(_mirar)
    if not encontrados:
        return []
    nombres: dict[str, str] = {}
    for nombre in sorted(encontrados):
        nombres.setdefault(nombre.lower(), nombre)
    prefijos = [f"{path_key(propia)}/" for propia in propias]
    rutas = await session.scalars(
        select(File.path_lower).where(
            File.status.in_(ON_DISK),
            or_(
                *[
                    File.path_lower.startswith(prefijo, autoescape=True)
                    for prefijo in prefijos
                ]
            ),
        )
    )
    cuenta = dict.fromkeys(nombres, 0)
    for ruta in rutas:
        for prefijo in prefijos:
            if not ruta.startswith(prefijo):
                continue
            resto = ruta.removeprefix(prefijo)
            cabeza = resto.split("/", 1)[0] if "/" in resto else ""
            if cabeza in cuenta:
                cuenta[cabeza] += 1
            break
    return [
        {
            "id": f"folder:{nombre}",
            "name": nombre,
            "parent": None,
            "files": cuenta[clave],
        }
        for clave, nombre in nombres.items()
    ]


def _taken_names(folder: Path) -> set[str]:
    try:
        return {item.name.lower() for item in folder.iterdir()}
    except OSError:
        return set()


def _exact_name_exists(path: Path) -> bool:
    try:
        return path.name in os.listdir(path.parent)
    except OSError:
        return False


class RenameRequest(BaseModel):
    ids: list[RowId] = Field(min_length=1, max_length=BATCH_MAX)
    template: str = Field(default="{artist} - {title}", min_length=1, max_length=200)
    dry_run: bool = False


_ILEGALES = str.maketrans({c: None for c in '\\/:*?"<>|\x00'})


def _rendered_name(item: File, template: str) -> str:
    datos = {"artist": item.tag_artist, "title": item.tag_title}
    faltan = [clave for clave, valor in datos.items() if not (valor or "").strip()]
    if faltan:
        raise ValueError(f"the file has no {' and no '.join(faltan)} tag")
    try:
        campos = list(Formatter().parse(template))
    except ValueError as error:
        raise ValueError(f"the template is not valid: {error}") from error
    for _, campo, spec, _ in campos:
        if campo is None:
            continue
        if campo not in datos:
            admitidos = " and ".join((f"{{{clave}}}" for clave in datos))
            raise ValueError(
                f"the template does not know {{{campo}}}. Only {admitidos} are allowed."
            )
        if spec and "{" in spec:
            raise ValueError(
                "the template cannot nest one field inside another field's format"
            )
        if any(
            (int(numero) > _NOMBRE_MAX_BYTES for numero in re.findall("\\d+", spec))
        ):
            raise ValueError(
                "the template asks for a name longer than the file system allows"
            )
    try:
        nombre = template.format(**{k: v.strip() for k, v in datos.items()})
    except (KeyError, IndexError, ValueError, AttributeError, TypeError) as error:
        raise ValueError(f"the template is not valid: {error}") from error
    limpio = nombre.translate(_ILEGALES).strip().strip(".")
    if not limpio:
        raise ValueError("the name is empty once illegal characters are removed")
    malo = _rechazar_si_no_es_un_nombre(limpio)
    if malo is not None:
        raise ValueError(malo)
    return limpio


class TagsRequest(BaseModel):
    id: RowId
    artist: str = Field(min_length=1, max_length=300)
    title: str = Field(min_length=1, max_length=300)


@router.post("/collection/tags", summary="Fix artist and title inside audio files")
async def fix_tags(body: TagsRequest, session: Session) -> dict[str, Any]:
    item = await session.get(File, body.id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    if not is_own_root(item.path):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This file is not in your collection. Tags are only written for files Lydarr administers — inside Lidarr's folders they would be overwritten.",
        )
    if item.status is not FileStatus.PRESENT:
        raise HTTPException(status.HTTP_409_CONFLICT, "This file is not on disk")
    ruta = Path(item.path)
    if await asyncio.to_thread(ruta.is_symlink):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This file is a symbolic link. Lydarr does not write tags through links.",
        )
    try:
        await asyncio.to_thread(validate_within_root, ruta)
    except PathValidationError as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from error
    if (await asyncio.to_thread(ruta.stat)).st_nlink > 1:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This file is hard-linked to another copy, usually the one in your downloads: writing its tags would change that copy too.",
        )
    tarea = await session.scalar(select(Task).where(Task.name == TASK_EMBEDDED))
    if tarea is not None and lock_is_live(tarea):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Embedded lyrics is rewriting tags right now. Try again when it finishes.",
        )
    try:
        await asyncio.to_thread(
            etiquetas.write_artist_and_title,
            item.path,
            artist=body.artist,
            title=body.title,
        )
    except etiquetas.TagError as error:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)
        ) from error
    item.tag_artist = body.artist.strip()
    item.tag_title = body.title.strip()
    await record_action(
        session,
        ActionType.FILE_TAGS_FIXED,
        entity_type=EntityType.FILE,
        entity_id=item.id,
        detail={"artist": item.tag_artist, "title": item.tag_title},
    )
    await session.commit()
    return {"artist": item.tag_artist, "title": item.tag_title}


def _renombrar(origen: Path, destino: Path) -> None:
    if path_key(origen) != path_key(destino):
        move_verified(origen, destino)
        return
    temporal = origen.with_name(f".{origen.name}.lydarr-renombrando")
    ausente = presencia.Presence.ABSENT
    if presencia.presence(temporal, follow_symlinks=False) is not ausente:
        raise FileExistsError(f"{temporal} is already there")
    move_verified(origen, temporal)
    try:
        move_verified(temporal, destino)
    except MovedButUnverified:
        raise
    except (OSError, PathValidationError):
        try:
            move_verified(temporal, origen)
        except MovedButUnverified:
            log.warning("The audio went back to %s, unconfirmed", origen)
        except (OSError, PathValidationError):
            log.error("The audio was left at %s: rename it by hand", temporal)
        raise


def _lyric_name_taken(destino: Path, solo_mayusculas: bool) -> bool:
    letras = [destino.with_suffix(sufijo) for sufijo in (".lrc", ".txt")]
    if solo_mayusculas:
        return any((_exact_name_exists(letra) for letra in letras))
    usados = _taken_names(destino.parent)
    return any((letra.name.lower() in usados for letra in letras))


@router.post("/collection/rename", summary="Rename files, with their .lrc")
async def rename_in_collection(body: RenameRequest, session: Session) -> dict[str, Any]:
    resultados: list[dict[str, Any]] = []
    reservados: set[str] = set()
    for file_id in body.ids:
        item = await session.get(File, file_id)
        if item is None:
            resultados.append({"id": file_id, "refused": True, "reason": "not_found"})
            continue
        if not is_own_root(item.path):
            resultados.append(
                {"id": file_id, "refused": True, "reason": "not_in_collection"}
            )
            continue
        if item.status not in ON_DISK:
            resultados.append({"id": file_id, "refused": True, "reason": "not_present"})
            continue
        origen = Path(item.path)
        try:
            nombre = _rendered_name(item, body.template)
        except ValueError as error:
            resultados.append({"id": file_id, "refused": True, "reason": str(error)})
            continue
        destino = origen.with_name(f"{nombre}{origen.suffix}")
        clave = path_key(destino)
        if destino.name == origen.name:
            resultados.append(
                {"id": file_id, "from": str(origen), "to": str(destino), "same": True}
            )
            continue
        solo_mayusculas = clave == path_key(origen)
        ocupado = (
            await asyncio.to_thread(_exact_name_exists, destino)
            if solo_mayusculas
            else destino.name.lower()
            in await asyncio.to_thread(_taken_names, destino.parent)
        )
        if not ocupado:
            ocupado = await asyncio.to_thread(
                _lyric_name_taken, destino, solo_mayusculas
            )
        letras = {path_key(destino.with_suffix(sufijo)) for sufijo in (".lrc", ".txt")}
        if clave in reservados or letras & reservados or ocupado:
            resultados.append({"id": file_id, "refused": True, "reason": "name_taken"})
            continue
        reservados |= {clave, *letras}
        if body.dry_run:
            resultados.append({"id": file_id, "from": str(origen), "to": str(destino)})
            continue
        link = await session.scalar(
            select(FileLyrics).where(FileLyrics.file_id == item.id)
        )
        compañero = lyric_file_for(origen, link.lrc_path if link else None)
        try:
            lleva_lrc = await asyncio.to_thread(presencia.exists, compañero)
            await asyncio.to_thread(_renombrar, origen, destino)
        except MovedButUnverified as error:
            log.warning("Renamed but not verified: %s", error)
        except (OSError, PathValidationError) as error:
            log.error("Could not rename %s: %s", origen, error)
            resultados.append(
                {"id": file_id, "refused": True, "reason": "rename_failed"}
            )
            continue
        item.path = str(destino)
        item.path_lower = clave
        lrc_destino: str | None = None
        if lleva_lrc:
            esperado = destino.with_suffix(compañero.suffix)
            try:
                await asyncio.to_thread(_renombrar, compañero, esperado)
                lrc_destino = str(esperado)
            except (OSError, PathValidationError, MovedButUnverified) as error:
                log.warning("The audio was renamed but its .lrc was not: %s", error)
                item.has_lrc = False
        if link is not None and lrc_destino is not None:
            link.lrc_path = lrc_destino
            link.lrc_path_lower = path_key(lrc_destino)
        item_id = item.id
        await record_action(
            session,
            ActionType.FILE_RENAMED_IN_COLLECTION,
            entity_type=EntityType.FILE,
            entity_id=item_id,
            detail={"from": str(origen), "to": str(destino), "lyric": lrc_destino},
        )
        await session.commit()
        resultados.append({"id": file_id, "from": str(origen), "to": str(destino)})
        log.info("Renamed in the collection: %s -> %s", origen.name, destino.name)
    return {"results": resultados}


@router.post("/collection/move", summary="Move files into My Own Collection")
async def move_into_collection(body: MoveRequest, session: Session) -> dict[str, Any]:
    movidos: list[dict[str, str]] = []
    rechazados: list[dict[str, str]] = []
    _collection_root()
    motivo = await descartes.collection_unavailable(session)
    if motivo is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Your collection folder is not available right now: {motivo}",
        )
    for file_id in body.ids:
        item = await session.get(File, file_id)
        if item is None:
            rechazados.append({"id": str(file_id), "reason": "not_found"})
            continue
        if item.catalog_status is CatalogStatus.CATALOGED:
            rechazados.append({"id": str(file_id), "reason": "cataloged"})
            continue
        if await _lidarr_lo_conoce(session, item):
            rechazados.append({"id": str(file_id), "reason": "lidarr_manages_it"})
            continue
        if item.status not in ON_DISK:
            rechazados.append({"id": str(file_id), "reason": "not_present"})
            continue
        destino = _destination(item, body.folder)
        if path_key(destino) == item.path_lower:
            rechazados.append({"id": str(file_id), "reason": "already_there"})
            continue
        if destino.name.lower() in await asyncio.to_thread(
            _taken_names, destino.parent
        ):
            rechazados.append({"id": str(file_id), "reason": "name_taken"})
            continue
        origen = item.path
        link = await session.scalar(
            select(FileLyrics).where(FileLyrics.file_id == item.id)
        )
        compañero = lyric_file_for(origen, link.lrc_path if link else None)
        try:
            lleva_lrc = await asyncio.to_thread(presencia.exists, compañero)
            await asyncio.to_thread(_mkdirp, destino.parent)
            await asyncio.to_thread(move_verified, origen, destino)
        except MovedButUnverified as error:
            log.warning("Moved into the collection but not verified: %s", error)
        except (OSError, PathValidationError) as error:
            log.error("Could not move %s into the collection: %s", origen, error)
            rechazados.append({"id": str(file_id), "reason": "move_failed"})
            continue
        item.path = str(destino)
        item.path_lower = path_key(destino)
        lrc_destino: str | None = None
        if lleva_lrc:
            esperado = destino.with_suffix(compañero.suffix)
            try:
                await asyncio.to_thread(move_verified, compañero, esperado)
                lrc_destino = str(esperado)
            except (OSError, PathValidationError, MovedButUnverified) as error:
                log.warning("The audio moved but its .lrc did not: %s", error)
                item.has_lrc = False
        if link is not None and lrc_destino is not None:
            link.lrc_path = lrc_destino
            link.lrc_path_lower = path_key(lrc_destino)
        item_id = item.id
        await record_action(
            session,
            ActionType.FILE_MOVED_TO_COLLECTION,
            entity_type=EntityType.FILE,
            entity_id=item_id,
            detail={"from": origen, "to": str(destino), "lyric": lrc_destino},
        )
        await session.commit()
        movidos.append({"id": str(item_id), "to": str(destino)})
        log.info("Moved into the collection: %s -> %s", origen, destino)
    return {"moved": movidos, "refused": rechazados}


class DeleteRequest(BaseModel):
    ids: list[RowId] = Field(min_length=1, max_length=BATCH_MAX)
    confirm: StrictBool = False


async def _lidarr_lo_conoce(session: AsyncSession, item: File) -> bool:
    formas = await asyncio.to_thread(comparable_forms, item.path)
    return (
        await session.scalar(
            select(Track.id)
            .where(in_values(Track.lidarr_file_path_lower, formas))
            .limit(1)
        )
        is not None
    )


@router.post("/collection/delete", summary="Send files to the recycle bin")
async def delete_from_collection(
    body: DeleteRequest, session: Session
) -> dict[str, Any]:
    apartados: list[dict[str, Any]] = []
    rechazados: list[dict[str, str]] = []
    _collection_root()
    motivo = await descartes.collection_unavailable(session)
    if motivo is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Your collection folder is not available right now: {motivo}",
        )
    if not get_app_settings().recycle_enabled and (not body.confirm):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"The recycle bin is off, so {len(body.ids)} file(s) would be deleted for good. Send confirm: true to go ahead. Nothing was changed.",
        )
    for file_id in body.ids:
        item = await session.get(File, file_id)
        if item is None:
            rechazados.append({"id": str(file_id), "reason": "not_found"})
            continue
        try:
            validate_within_root(item.path)
        except PathValidationError:
            rechazados.append({"id": str(file_id), "reason": "outside_library"})
            continue
        if await _lidarr_lo_conoce(session, item):
            rechazados.append({"id": str(file_id), "reason": "lidarr_manages_it"})
            continue
        if item.catalog_status is CatalogStatus.CATALOGED:
            rechazados.append({"id": str(file_id), "reason": "cataloged"})
            continue
        if item.status not in ON_DISK:
            rechazados.append({"id": str(file_id), "reason": "not_present"})
            continue
        hecho = await _set_aside(session, item)
        if "refused" in hecho:
            rechazados.append({"id": str(file_id), "reason": hecho["refused"]})
            continue
        apartados.append(hecho)
    return {"discarded": apartados, "refused": rechazados}


def _archivos_dentro(carpeta: Path) -> list[Path]:
    return sorted(
        (
            hijo
            for hijo in carpeta.rglob("*")
            if not hijo.is_symlink()
            and presencia.presence(hijo) is presencia.Presence.FILE
        )
    )


async def _set_aside(session: AsyncSession, item: File) -> dict[str, Any]:
    origen = Path(item.path)
    escrita = await session.scalar(
        select(FileLyrics.lrc_path).where(FileLyrics.file_id == item.id)
    )
    compañero = lyric_file_for(item.path, escrita)
    try:
        lleva_lrc = await asyncio.to_thread(presencia.exists, compañero)
    except OSError as error:
        log.error("Could not look at %s: %s", compañero, error)
        return {"id": str(item.id), "refused": "move_failed"}
    origen_str = item.path
    item_id = item.id
    sin_confirmar = False
    try:
        destino = (await asyncio.to_thread(discard_file, origen)).to
    except RecycleError as error:
        if error.destination is None:
            log.error("Could not set aside %s: %s", origen, error)
            return {"id": str(item_id), "refused": "move_failed"}
        destino = Path(error.destination)
        sin_confirmar = True
        log.warning("Set aside but not verified: %s (%s)", origen_str, error)
    lrc_destino: str | None = None
    lrc_borrado = False
    if lleva_lrc:
        try:
            lrc_retirado = (await asyncio.to_thread(discard_file, compañero)).to
            lrc_destino = str(lrc_retirado) if lrc_retirado is not None else None
            lrc_borrado = lrc_retirado is None
        except RecycleError as error:
            log.warning("The audio was set aside but its .lrc was not: %s", error)
    if destino is not None:
        await descartes.record(
            session,
            origin=origen_str,
            destination=destino,
            reason=DiscardReason.DELETED,
            file_id=item_id,
        )
    if lrc_destino is not None:
        await descartes.record(
            session,
            origin=str(compañero),
            destination=lrc_destino,
            reason=DiscardReason.DELETED,
            file_id=item_id,
        )
    item.status = FileStatus.MISSING
    item.missing_scans = 0
    item.has_lrc = False
    if destino is None:
        await record_action(
            session,
            ActionType.FILE_DELETED,
            entity_type=EntityType.FILE,
            entity_id=item_id,
            detail={
                "path": origen_str,
                "lyric": str(compañero) if lrc_borrado else None,
            },
        )
        await session.commit()
        log.info("Deleted from the collection: %s", origen_str)
        return {"id": str(item_id), "deleted": True}
    await record_action(
        session,
        ActionType.FILE_RECYCLED,
        entity_type=EntityType.FILE,
        entity_id=item_id,
        detail={
            "from": origen_str,
            "to": str(destino),
            "lyric": lrc_destino,
            **({"verified": False} if sin_confirmar else {}),
        },
    )
    await session.commit()
    log.info("Set aside from the collection: %s -> %s", origen_str, destino)
    hecho: dict[str, Any] = {"id": str(item_id), "to": str(destino)}
    if sin_confirmar:
        hecho["unverified"] = True
    return hecho


_ORDENES = {
    "name": File.path_lower,
    "artist": File.tag_artist,
    "format": File.extension,
    "length": File.duration_s,
    "size": File.size,
    "lyric": File.has_lrc,
}
_ORDENES_DE_CALIDAD = {"quality": False, "class": True}


async def _pagina_por_calidad(
    session: Any, condicion: tuple[Any, ...], page: Any, *, desc: bool, por_clase: bool
) -> list[File]:
    audio = await session.execute(
        select(
            File.id,
            File.path_lower,
            File.codec,
            File.bit_depth,
            File.sample_rate,
            File.bitrate,
        ).where(*condicion)
    )
    claves = [
        (
            file_id,
            ruta,
            quality_sort_key(
                codec, bit_depth, sample_rate, bitrate, by_class_only=por_clase
            ),
        )
        for file_id, ruta, codec, bit_depth, sample_rate, bitrate in audio
    ]
    ordenadas = sorted_unknown_last(
        claves, lambda fila: fila[2], desc=desc, tiebreak=lambda fila: fila[1]
    )
    ids = [fila[0] for fila in ordenadas[page.offset : page.offset + page.limit]]
    if not ids:
        return []
    por_id = {
        fila.id: fila
        for fila in await session.scalars(select(File).where(in_values(File.id, ids)))
    }
    return [por_id[file_id] for file_id in ids if file_id in por_id]


async def _pagina_por_motivo(
    session: Any, condicion: tuple[Any, ...], page: Any, *, desc: bool
) -> list[File]:
    todas = (
        await session.execute(
            select(
                File.id,
                File.path,
                File.path_lower,
                File.audio_hash,
                File.tag_artist,
                File.tag_title,
            ).where(*condicion)
        )
    ).all()
    motivos = await uncataloged_reasons(session, todas)
    ordenadas = sorted_unknown_last(
        todas,
        lambda fila: reason_sort_key(motivos.get(fila.id)),
        desc=desc,
        tiebreak=lambda fila: fila.path_lower or "",
    )
    ids = [fila.id for fila in ordenadas[page.offset : page.offset + page.limit]]
    archivos = {
        archivo.id: archivo
        for archivo in await session.scalars(
            select(File).where(in_values(File.id, ids))
        )
    }
    return [archivos[i] for i in ids if i in archivos]


def _node_filter(node: str) -> tuple[Any, ...]:
    presentes = (File.status.in_(ON_DISK),)
    propias = _own_prefixes()
    if node == "review":
        if not propias:
            return (*presentes, File.catalog_status == CatalogStatus.UNCATALOGED)
        dentro = or_(
            *[File.path_lower.startswith(raiz, autoescape=True) for raiz in propias]
        )
        return (*presentes, File.catalog_status == CatalogStatus.UNCATALOGED, ~dentro)
    if node == "collection":
        if not propias:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "No collection folder is configured. Set one in Settings → Library.",
            )
        return (
            *presentes,
            or_(
                *[File.path_lower.startswith(raiz, autoescape=True) for raiz in propias]
            ),
        )
    if node.startswith("folder:"):
        nombre = node.removeprefix("folder:").strip().strip("/")
        if not nombre or nombre != Path(nombre).name or nombre in {".", ".."}:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "The folder must be a single name, not a path.",
            )
        raices = own_roots()
        return (
            *presentes,
            or_(
                *[
                    File.path_lower.startswith(
                        f"{path_key(Path(propia) / nombre)}/", autoescape=True
                    )
                    for propia in raices
                ]
            ),
        )
    raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown node: {node}")


@router.get("/collection/files", summary="Files of a folder in the tree")
async def collection_files(
    session: Session,
    page: Pagination,
    node: str = "review",
    sort: str = "name",
    desc: bool = False,
    q: Annotated[str, Query(max_length=200)] = "",
    initial: Annotated[str | None, Query(pattern=INITIAL_PATTERN)] = None,
) -> dict[str, Any]:
    sort_column(sort, [*_ORDENES, *_ORDENES_DE_CALIDAD, "reason"])
    del_nodo = _node_filter(node)
    artista = case((File.tag_artist.is_(None), ""), else_=File.tag_search)
    condicion = (
        *del_nodo,
        every_word_in(
            search_words(q),
            File.tag_search,
            func.replace(func.replace(File.path_lower, "/", " "), "_", " "),
        ),
        initial_is(initial, artista),
    )
    total = await session.scalar(
        select(func.count()).select_from(File).where(*condicion)
    )
    if sort == "reason":
        filas = await _pagina_por_motivo(session, condicion, page, desc=desc)
    elif sort in _ORDENES_DE_CALIDAD:
        filas = await _pagina_por_calidad(
            session, condicion, page, desc=desc, por_clase=_ORDENES_DE_CALIDAD[sort]
        )
    else:
        columna = _ORDENES[sort]
        clave = columna.desc() if desc else columna.asc()
        filas = list(
            await session.scalars(
                select(File)
                .where(*condicion)
                .order_by(clave.nulls_last(), File.path_lower)
                .limit(page.limit)
                .offset(page.offset)
            )
        )
    motivos = await uncataloged_reasons(session, filas)
    letras: dict[int, tuple[int, str, str | None]] = {}
    if filas:
        for file_id, lyrics_id, estado, lrc_path in await session.execute(
            select(FileLyrics.file_id, Lyrics.id, Lyrics.status, FileLyrics.lrc_path)
            .join(Lyrics, FileLyrics.lyrics_id == Lyrics.id)
            .where(in_values(FileLyrics.file_id, [fila.id for fila in filas]))
        ):
            letras[file_id] = (lyrics_id, estado.value, lrc_path)
    return {
        **page_head(total, page),
        "node": node,
        "lyrics": await _lyric_breakdown(session, del_nodo),
        "initials": sorted(
            await session.scalars(
                select(initial_of(artista)).where(*del_nodo).distinct()
            )
        ),
        "warning": "tag_data",
        "items": [
            {
                "id": fila.id,
                "name": Path(fila.path).name,
                "dir": str(Path(fila.path).parent),
                "tags": {
                    "artist": fila.tag_artist,
                    "title": fila.tag_title,
                    "album": fila.tag_album,
                    "album_mbid": fila.tag_album_mbid,
                    "embedded_lyrics": fila.has_embedded_lyrics,
                    "embedded_cover": fila.has_embedded_cover,
                },
                "audio": {
                    "format": fila.extension,
                    "codec": fila.codec,
                    "bit_depth": fila.bit_depth,
                    "sample_rate": fila.sample_rate,
                    "bitrate": fila.bitrate,
                    "quality_class": classify_badge(
                        fila.codec, fila.bit_depth, fila.sample_rate, fila.bitrate
                    ),
                    "duration_s": fila.duration_s,
                    "duration_suspect": fila.duration_suspect,
                    "bytes": fila.size,
                    "hash": fila.audio_hash,
                },
                "lyric": {
                    "id": (letras.get(fila.id) or (None, None, None))[0],
                    "state": (letras.get(fila.id) or (None, None, None))[1],
                    "path": (letras.get(fila.id) or (None, None, None))[2],
                    "on_disk": fila.has_lrc,
                    "accepted_invalid": comparar_lrc.accepted_but_invalid(fila),
                },
                "reason": motivos[fila.id],
                "state": node if node in {"review", "collection"} else "collection",
            }
            for fila in filas
        ],
    }


class FolderRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)


@router.post("/collection/folders", summary="Create a folder in My Own Collection")
async def create_collection_folder(
    body: FolderRequest, session: Session
) -> dict[str, Any]:
    _collection_root()
    motivo = await descartes.collection_unavailable(session)
    if motivo is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Your collection folder is not available right now: {motivo}",
        )
    nombre = body.name.strip().strip("/")
    if (
        not nombre
        or nombre != Path(nombre).name
        or (not nombre.strip("."))
        or ("\\" in nombre)
    ):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "The folder must be a single name, not a path."
        )
    malo = _rechazar_si_no_es_un_nombre(nombre)
    if malo is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, malo)
    if nombre.lower() == recycle_bin_name().lower():
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{nombre} is the recycle bin, which has its own place in the tree.",
        )
    raiz = Path(_collection_root())
    if nombre.lower() in await asyncio.to_thread(_taken_names, raiz):
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"{nombre} already exists in your collection."
        )
    destino = raiz / nombre
    try:
        validate_within_root(destino, root=raiz)
    except PathValidationError as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from error
    try:
        await asyncio.to_thread(_mkdirp, destino)
    except OSError as error:
        log.error("Could not create %s: %s", destino, error)
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            f"The folder could not be created: {error.strerror or 'unknown error'}",
        ) from error
    log.info("Created a collection folder: %s", destino)
    return {"id": f"folder:{nombre}", "name": nombre, "path": str(destino)}


@router.get("/collection/stats", summary="Figures of My Own Collection")
async def collection_stats(session: Session) -> dict[str, Any]:
    presentes = (File.status.in_(ON_DISK),)
    fuera = list(
        await session.scalars(
            select(File).where(
                *presentes, File.catalog_status == CatalogStatus.UNCATALOGED
            )
        )
    )
    motivos = await uncataloged_reasons(session, fuera)
    por_motivo: dict[str, int] = {}
    for motivo in motivos.values():
        por_motivo[motivo["code"]] = por_motivo.get(motivo["code"], 0) + 1
    raices = [
        (path_key(raiz), len(Path(path_key(raiz)).parts))
        for raiz in local_roots()
        if not is_own_root(raiz)
    ]
    carpetas: dict[str, str] = {}
    for fila in fuera:
        for raiz, profundidad in raices:
            if not is_under(fila.path_lower, raiz, itself=False):
                continue
            resto = fila.path_lower.removeprefix(f"{raiz}/")
            if "/" in resto:
                partes = Path(fila.path).parts
                if len(partes) > profundidad:
                    carpetas[f"{raiz}/{resto.split('/', 1)[0]}"] = partes[profundidad]
            break
    en_disco: dict[str, int] = dict.fromkeys(carpetas, 0)
    catalogados: dict[str, int] = dict.fromkeys(carpetas, 0)
    if carpetas and raices:
        filas = await session.execute(
            select(File.path_lower, File.catalog_status).where(
                *presentes,
                or_(
                    *[
                        File.path_lower.startswith(f"{raiz}/", autoescape=True)
                        for raiz, _ in raices
                    ]
                ),
            )
        )
        for ruta, estado in filas:
            for prefijo in carpetas:
                if not is_under(ruta, prefijo, itself=False):
                    continue
                en_disco[prefijo] += 1
                if estado is CatalogStatus.CATALOGED:
                    catalogados[prefijo] += 1
                break
    por_carpeta = [
        {
            "name": nombre,
            "on_disk": en_disco[prefijo],
            "cataloged": catalogados[prefijo],
            "extra": en_disco[prefijo] - catalogados[prefijo],
        }
        for prefijo, nombre in sorted(carpetas.items(), key=lambda par: par[1].lower())
    ]
    return {
        "total": len(fuera),
        "library": await session.scalar(
            select(func.count()).select_from(File).where(*presentes)
        )
        or 0,
        "bin_retention_days": descartes.bin_retention_days(),
        "bin_notice_days": get_app_settings().discarded_notice_days,
        "by_artist_folder": por_carpeta,
        "by_reason": por_motivo,
        "known": {
            "artist_tag": sum((1 for fila in fuera if (fila.tag_artist or "").strip())),
            "album_tag": sum((1 for fila in fuera if (fila.tag_album or "").strip())),
            "album_mbid": sum(
                (1 for fila in fuera if (fila.tag_album_mbid or "").strip())
            ),
            "duration": sum((1 for fila in fuera if fila.duration_s is not None)),
            "lyric": sum((1 for fila in fuera if fila.has_lrc)),
        },
    }


@router.delete(
    "/collection/folders/{name}", summary="Delete a folder from My Own Collection"
)
async def delete_collection_folder(
    name: str, session: Session, with_files: bool = False, for_good: bool = False
) -> dict[str, Any]:
    _collection_root()
    motivo = await descartes.collection_unavailable(session)
    if motivo is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Your collection folder is not available right now: {motivo}",
        )
    limpio = name.strip().strip("/")
    if not limpio or limpio != Path(limpio).name or limpio in {".", ".."}:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "The folder must be a single name, not a path."
        )
    malo = _rechazar_si_no_es_un_nombre(limpio)
    if malo is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, malo)
    if limpio.lower() == recycle_bin_name().lower():
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "That is the recycle bin. Empty it from My Own Collection, Recycle bin.",
        )
    raiz = Path(_collection_root())
    destino = raiz / limpio
    if await asyncio.to_thread(destino.is_symlink):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"{limpio} is a link to another folder, and Lydarr does not delete through links. Remove the link outside Lydarr, or delete the real folder.",
        )
    hay = await asyncio.to_thread(
        presence_or_409, destino, f"{limpio} cannot be read right now."
    )
    if hay is not presencia.Presence.DIR:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"{limpio} is not a folder of your collection."
        )
    de_lidarr = await asyncio.to_thread(lidarr_root_within, destino)
    if de_lidarr is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{limpio} holds {de_lidarr}, which is one of Lidarr's root folders. Lydarr will not delete it: your own music folder should sit beside Lidarr's, not around it.",
        )
    conocidos = await session.scalar(
        select(func.count())
        .select_from(File)
        .where(
            File.status.in_(ON_DISK),
            File.path_lower.startswith(f"{path_key(destino)}/", autoescape=True),
        )
    )
    contenido = await asyncio.to_thread(_archivos_dentro, destino)
    if conocidos > len(contenido):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{limpio} shows {len(contenido)} file(s) but Lydarr knows of {conocidos} in it, so it is probably not mounted right now. Nothing was touched.",
        )
    if len(contenido) > BATCH_MAX:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{limpio} holds {len(contenido)} files, more than the {BATCH_MAX} a single delete can handle. Move some of them out first.",
        )
    para_siempre = not recycle_enabled()
    if contenido and (not with_files or (para_siempre and (not for_good))):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "holds_files_for_good" if para_siempre else "holds_files",
                "files": len(contenido),
                "message": f"{limpio} still holds {len(contenido)} file(s). Confirm to "
                + (
                    "delete them for good"
                    if para_siempre
                    else "set them aside in the recycle bin"
                )
                + " and delete the folder.",
            },
        )
    dentro_de = File.path_lower.startswith(f"{path_key(destino)}/", autoescape=True)
    filas = {
        fila.path_lower: fila
        for fila in await session.scalars(
            select(File).where(File.status.in_(ON_DISK), dentro_de)
        )
    }
    conocidas = set(await session.scalars(select(File.path_lower).where(dentro_de)))
    conocidas |= {
        path_key(letra) for ruta in conocidas for letra in lyric_paths_for(ruta)
    }
    apartados: list[dict[str, Any]] = []
    rechazados: list[dict[str, Any]] = []
    for fila in filas.values():
        if fila.catalog_status is CatalogStatus.CATALOGED:
            rechazados.append({"path": fila.path, "reason": "cataloged"})
            continue
        if await _lidarr_lo_conoce(session, fila):
            rechazados.append({"path": fila.path, "reason": "lidarr_manages_it"})
            continue
        hecho = await _set_aside(session, fila)
        if "refused" in hecho:
            rechazados.append({"path": fila.path, "reason": hecho["refused"]})
            continue
        apartados.append(hecho)
    try:
        sueltos = await asyncio.to_thread(_archivos_dentro, destino)
    except OSError as error:
        log.error("Could not list %s after setting its files aside: %s", destino, error)
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{len(apartados)} file(s) were {set_aside_words()[0]}, but {limpio} could not be read afterwards, so the folder was not deleted.",
        ) from error
    for suelto in sueltos:
        if path_key(suelto) in conocidas:
            continue
        hecho = await descartes.set_aside_unknown(
            session,
            suelto,
            action=ActionType.FILE_RECYCLED,
            reason=DiscardReason.DELETED,
        )
        if "refused" in hecho:
            rechazados.append({"path": str(suelto), "reason": hecho["refused"]})
            continue
        apartados.append(hecho)

    def _quitar() -> str | None:
        for carpeta in sorted(
            (
                hijo
                for hijo in destino.rglob("*")
                if presencia.presence(hijo) is presencia.Presence.DIR
            ),
            key=lambda ruta: len(ruta.parts),
            reverse=True,
        ):
            with suppress(OSError):
                carpeta.rmdir()
        try:
            destino.rmdir()
        except OSError as error:
            return str(error)
        return None

    fallo = await asyncio.to_thread(_quitar)
    if fallo is not None:
        log.error("Could not remove %s: %s", destino, fallo)
        quedaron = await asyncio.to_thread(_lo_que_quedo, destino)
        motivos = sorted({item["reason"] for item in rechazados})
        porque = (
            f" Lydarr refused {len(rechazados)}: {', '.join(motivos)}."
            if motivos
            else ""
        )
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{len(apartados)} file(s) were {set_aside_words()[0]}, but {limpio} still holds {_nombrar(quedaron)}, which Lydarr could not move, so the folder was not deleted.{porque} A library scan may sort that out.",
        )
    log.info("Removed a collection folder: %s (%d set aside)", destino, len(apartados))
    return {"deleted": limpio, "discarded": apartados, "refused": rechazados}


def _lo_que_quedo(carpeta: Path) -> list[str]:
    try:
        return sorted((hijo.name for hijo in carpeta.iterdir()))
    except OSError:
        return []


def _nombrar(nombres: list[str], tope: int = 3) -> str:
    if not nombres:
        return "something"
    visibles = ", ".join(nombres[:tope])
    resto = len(nombres) - tope
    return f"{visibles} and {resto} more" if resto > 0 else visibles


async def _lyric_breakdown(
    session: AsyncSession, condicion: tuple[Any, ...]
) -> dict[str, int]:
    reparto = {"synced": 0, "plain": 0, "instrumental": 0, "none": 0}
    filas = await session.execute(
        select(Lyrics.status, func.count())
        .select_from(File)
        .outerjoin(FileLyrics, FileLyrics.file_id == File.id)
        .outerjoin(Lyrics, FileLyrics.lyrics_id == Lyrics.id)
        .where(*condicion)
        .group_by(Lyrics.status)
    )
    for estado, cuantos in filas:
        reparto[coverage_bucket(estado)] += cuantos
    return reparto


class RescanRequest(BaseModel):
    folder: str = Field(default="", max_length=200)
    force: bool = False


_RESCAN_FRESH = timedelta(minutes=3)


@router.post("/collection/rescan", summary="Rescan My Own Collection")
async def rescan_collection(body: RescanRequest, session: Session) -> dict[str, Any]:
    if not body.force:
        fila = await session.scalar(
            select(Task).where(Task.name == p2_escaneo.TASK_COLLECTION)
        )
        ultimo = fila.last_finished_at if fila else None
        if ultimo is not None and utcnow() - ultimo < _RESCAN_FRESH:
            return {"scanned": False, "fresh": True}
    carpeta: Path | None = None
    if body.folder.strip():
        raiz = descartes.collection_root()
        nombre = body.folder.strip()
        if raiz is None or Path(nombre).name != nombre or nombre in {".", ".."}:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "folder: a folder name inside your collection, not a path.",
            )
        try:
            hermanas = await asyncio.to_thread(os.listdir, raiz)
        except OSError as error:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Your collection cannot be read right now."
            ) from error
        hay = await asyncio.to_thread(
            presence_or_409,
            Path(raiz) / nombre,
            "Your collection cannot be read right now.",
        )
        if nombre not in hermanas or hay is not presencia.Presence.DIR:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND, f"There is no folder called {nombre}."
            )
        carpeta = Path(raiz) / nombre
    try:
        result = await p2_escaneo.scan_collection(carpeta)
    except TaskBusy as error:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "A scan is running right now; try again when it finishes.",
        ) from error
    return {
        "scanned": bool(result.scopes),
        "fresh": False,
        "status": result.status.value,
        "files_new": result.files_new,
        "files_missing": result.files_missing,
        "message": result.message,
    }
