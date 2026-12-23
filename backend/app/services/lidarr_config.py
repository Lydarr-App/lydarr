from __future__ import annotations
import asyncio
import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.clients.lidarr import (
    LidarrClient,
    LidarrError,
    LidarrMediaManagementConfig,
    LidarrMetadataConfig,
    LidarrNamingConfig,
    LidarrRootFolderInfo,
)
from app.core.registro import get_logger
from app.core.settings_store import (
    get_app_settings,
    own_folders_resolved_problem,
    own_folders_text_problem,
    save_app_settings,
    setting_problem,
)
from app.db.base import in_values, utcnow
from app.db.enums import (
    ActionType,
    EntityType,
    FileStatus,
    MessageLevel,
    WriteAudioTags,
)
from app.db.models import Album, Artist, File, LidarrConfig, LidarrRootFolder, Track
from app.db.session import session_scope
from app.services import presencia
from app.services.avisos_raices import report_discarded_roots, report_removed_mappings
from app.services.historial import record_action
from app.services.mensajes import clear_message, raise_message
from app.services.rutas import (
    is_own_root,
    is_under,
    own_folder_overlaps,
    own_roots_apart,
    path_key,
    resolve_root_mapping,
    root_unavailable,
    unusable_folder_reason,
)

log = get_logger("LidarrConfig")
_ROW_ID = 1
MESSAGE_ROOT_FOLDERS_EMPTY = "lidarr_root_folders_empty"
MESSAGE_NO_ROOT_FOLDERS = "lidarr_no_root_folders"
MESSAGE_ROOT_FOLDER_UNRESOLVED = "lidarr_root_folder_unresolved"
MESSAGE_OWN_FOLDER_OVERLAP = "own_folder_overlaps_lidarr"


@dataclass(frozen=True, slots=True)
class RootFolderState:
    path: str
    accessible: bool | None
    free_space: int | None


@dataclass(frozen=True, slots=True)
class RefreshResult:
    ok: bool
    root_folders: int = 0
    removed_root_folders: int = 0
    message: str | None = None
    state: tuple[RootFolderState, ...] = ()


async def recycle_bin(session: AsyncSession) -> str | None:
    fila = await session.scalar(select(LidarrConfig))
    return fila.recycle_bin if fila is not None else None


READ_NOW_TIMEOUT_S = 5.0


async def read_now() -> bool:
    from app.core.settings_store import is_configured

    if not is_configured():
        return False
    try:
        async with LidarrClient(
            timeout=READ_NOW_TIMEOUT_S, retries=0, retry_backoff_s=0
        ) as lidarr:
            await refresh(lidarr)
    except Exception:
        log.exception("Reading the Lidarr configuration failed")
        return False
    return True


async def refresh(client: LidarrClient) -> RefreshResult:
    try:
        raices = await client.get_root_folders()
        media = await client.get_media_management_config()
        metadata = await client.get_metadata_config()
        naming = await client.get_naming_config()
    except LidarrError as error:
        log.warning("Lidarr configuration not refreshed: %s", error)
        return RefreshResult(ok=False, message=str(error))
    try:
        escritores: (
            dict[str, dict[str, bool]] | None
        ) = await client.get_metadata_writers()
    except LidarrError as error:
        log.info("Lidarr metadata writers not read: %s", error)
        escritores = None
    ahora = utcnow()
    etiquetas = _parse_write_audio_tags(metadata.write_audio_tags)
    raices = _resolve_collisions(raices)
    vistas = {path_key(raiz.source_path): raiz for raiz in raices}
    montajes = {
        clave: await asyncio.to_thread(resolve_root_mapping, raiz.source_path)
        for clave, raiz in vistas.items()
    }
    montajes = _resolve_mount_collisions(montajes, vistas)
    caidos = await asyncio.to_thread(_look_at_mounts, montajes.values())
    async with session_scope() as session:
        existentes = {
            path_key(fila.source_path): fila
            for fila in await session.scalars(select(LidarrRootFolder))
        }
        if not vistas:
            if existentes:
                antigua = min((fila.fetched_at for fila in existentes.values()))
                log.warning(
                    "Lidarr declares no root folders, and %d were known. Keeping them: an empty list is what a failure that was not reported looks like",
                    len(existentes),
                )
                await raise_message(
                    session,
                    MESSAGE_ROOT_FOLDERS_EMPTY,
                    level=MessageLevel.WARNING,
                    detail={"known": len(existentes), "since": antigua.isoformat()},
                )
            else:
                log.info("Lidarr has no root folders configured")
                await raise_message(
                    session, MESSAGE_NO_ROOT_FOLDERS, level=MessageLevel.INFO
                )
            await _store_config(
                session, media, metadata, naming, etiquetas, ahora, escritores
            )
            return RefreshResult(
                ok=True,
                root_folders=len(existentes),
                message="Lidarr declares no root folders",
            )
        await clear_message(session, MESSAGE_ROOT_FOLDERS_EMPTY)
        await clear_message(session, MESSAGE_NO_ROOT_FOLDERS)
        retiradas = 0
        for clave, fila in existentes.items():
            if clave in vistas:
                continue
            log.info("Lidarr root folder no longer declared: %r", fila.source_path)
            await record_action(
                session,
                ActionType.ROOT_FOLDER_REMOVED,
                entity_type=EntityType.ROOT_FOLDER,
                entity_id=fila.id,
                detail={"path": fila.path, "source_path": fila.source_path},
            )
            retiradas += 1
            await session.delete(fila)
        await _assign_mounts(
            session,
            [
                (fila, montajes[clave])
                for clave, fila in existentes.items()
                if clave in vistas
            ],
            caidos,
        )
        for clave, raiz in vistas.items():
            fila = existentes.get(clave)
            montaje = montajes[clave]
            if fila is None:
                session.add(_nueva_raiz(raiz, montaje, ahora))
                continue
            if fila.lidarr_id != raiz.lidarr_id:
                log.info(
                    "Lidarr renumbered root folder %r: %d is now %d",
                    fila.source_path,
                    fila.lidarr_id,
                    raiz.lidarr_id,
                )
                fila.lidarr_id = raiz.lidarr_id
            fila.name = raiz.name
            fila.source_path = raiz.source_path
            fila.fetched_at = ahora
        sin_resolver = sorted(
            (raiz.source_path for clave, raiz in vistas.items() if not montajes[clave])
        )
        if sin_resolver:
            afectados = await _afectados_por(session, sin_resolver)
            grave = afectados["artists"] > 0
            log.log(
                logging.ERROR if grave else logging.WARNING,
                "%d Lidarr root folders could not be located from Lydarr: %s%s",
                len(sin_resolver),
                ", ".join((repr(ruta) for ruta in sin_resolver)),
                f" — {afectados['artists']} artist(s) and {afectados['tracks']} track(s) cannot be read"
                if grave
                else "",
            )
            await raise_message(
                session,
                MESSAGE_ROOT_FOLDER_UNRESOLVED,
                level=MessageLevel.ERROR if grave else MessageLevel.WARNING,
                detail={
                    "paths": sin_resolver,
                    "artists": afectados["artists"],
                    "tracks": afectados["tracks"],
                    "artist_id": afectados["artist_id"],
                    "artist_name": afectados["artist_name"],
                },
            )
        else:
            await clear_message(session, MESSAGE_ROOT_FOLDER_UNRESOLVED)
        await _store_config(
            session, media, metadata, naming, etiquetas, ahora, escritores
        )
    await _persist_resolved_pairs(montajes, vistas)
    log.info(
        "Lidarr configuration read: %d root folders, recycle bin %r, audio tags %r, rename tracks %s",
        len(raices),
        media.recycle_bin or "not configured",
        etiquetas.value if etiquetas else "unknown",
        "on" if naming.rename_tracks else "off",
    )
    return RefreshResult(
        ok=True,
        root_folders=len(raices),
        removed_root_folders=retiradas,
        state=tuple(
            (
                RootFolderState(
                    path=raiz.path,
                    accessible=raiz.accessible,
                    free_space=raiz.free_space,
                )
                for raiz in raices
            )
        ),
    )


async def _afectados_por(
    session: AsyncSession, sin_resolver: list[str]
) -> dict[str, object]:
    prefijos = [path_key(ruta).rstrip("/") for ruta in sin_resolver if ruta]
    if not prefijos:
        return {"artists": 0, "tracks": 0, "artist_id": None, "artist_name": None}
    filas = await session.scalars(select(Artist).where(Artist.path.is_not(None)))
    artistas = [
        fila
        for fila in filas
        if any((is_under(path_key(fila.path or ""), prefijo) for prefijo in prefijos))
    ]
    if not artistas:
        return {"artists": 0, "tracks": 0, "artist_id": None, "artist_name": None}
    ids = [fila.id for fila in artistas]
    pistas = await session.scalar(
        select(func.count())
        .select_from(Track)
        .join(Album, Album.id == Track.album_id)
        .where(in_values(Album.artist_id, ids), Track.in_catalog.is_(True))
    )
    primero = min(artistas, key=lambda fila: fila.name or "")
    return {
        "artists": len(artistas),
        "tracks": pistas or 0,
        "artist_id": primero.id,
        "artist_name": primero.name,
    }


async def _store_config(
    session: AsyncSession,
    media: LidarrMediaManagementConfig,
    metadata: LidarrMetadataConfig,
    naming: LidarrNamingConfig,
    etiquetas: WriteAudioTags | None,
    ahora: datetime,
    escritores: dict[str, dict[str, bool]] | None,
) -> None:
    fila = await session.get(LidarrConfig, _ROW_ID)
    if fila is None:
        fila = LidarrConfig(id=_ROW_ID)
        session.add(fila)
    _fill(fila, media, metadata, naming, etiquetas)
    if escritores is not None:
        fila.metadata_writers = escritores
    fila.fetched_at = ahora


def _fill(
    fila: LidarrConfig,
    media: LidarrMediaManagementConfig,
    metadata: LidarrMetadataConfig,
    naming: LidarrNamingConfig,
    etiquetas: WriteAudioTags | None,
) -> None:
    fila.recycle_bin = media.recycle_bin
    fila.recycle_bin_source = media.recycle_bin_source
    fila.recycle_bin_cleanup_days = media.recycle_bin_cleanup_days
    fila.delete_empty_folders = media.delete_empty_folders
    fila.import_extra_files = media.import_extra_files
    fila.extra_file_extensions = media.extra_file_extensions
    fila.write_audio_tags = etiquetas
    fila.scrub_audio_tags = metadata.scrub_audio_tags
    fila.rename_tracks = naming.rename_tracks
    fila.replace_illegal_characters = naming.replace_illegal_characters
    fila.colon_replacement_format = _as_int(naming.colon_replacement_format)
    fila.artist_folder_format = naming.artist_folder_format
    fila.standard_track_format = naming.standard_track_format
    fila.multi_disc_track_format = naming.multi_disc_track_format


async def unsaved_mirror(client: LidarrClient) -> LidarrConfig | None:
    try:
        media = await client.get_media_management_config()
        metadata = await client.get_metadata_config()
        naming = await client.get_naming_config()
    except LidarrError as error:
        log.warning("Lidarr configuration could not be read: %s", error)
        return None
    fila = LidarrConfig(id=_ROW_ID)
    etiquetas = _parse_write_audio_tags(metadata.write_audio_tags)
    _fill(fila, media, metadata, naming, etiquetas)
    return fila


def _resolve_collisions(
    raices: list[LidarrRootFolderInfo],
) -> list[LidarrRootFolderInfo]:
    ganadoras: dict[str, LidarrRootFolderInfo] = {}
    for raiz in raices:
        clave = path_key(raiz.source_path)
        previa = ganadoras.get(clave)
        if previa is None:
            ganadoras[clave] = raiz
            continue
        log.warning(
            "Lidarr declares two root folders that are the same folder: %r (id %d) and %r (id %d). Keeping the first one",
            previa.source_path,
            previa.lidarr_id,
            raiz.source_path,
            raiz.lidarr_id,
        )
    return list(ganadoras.values())


def _resolve_mount_collisions(
    montajes: dict[str, str | None], vistas: dict[str, LidarrRootFolderInfo]
) -> dict[str, str | None]:
    resultado: dict[str, str | None] = {}
    por_destino: dict[str, str] = {}
    for clave, montaje in montajes.items():
        if montaje is None:
            resultado[clave] = None
            continue
        destino = path_key(montaje)
        previa = por_destino.get(destino)
        if previa is None:
            por_destino[destino] = clave
            resultado[clave] = montaje
            continue
        log.warning(
            "Lidarr roots %r and %r both resolve to %r. The second is left unresolved: add an explicit path mapping to say where it really is",
            vistas[previa].source_path,
            vistas[clave].source_path,
            montaje,
        )
        resultado[clave] = None
    return resultado


def _nueva_raiz(
    raiz: LidarrRootFolderInfo, montaje: str | None, ahora: object
) -> LidarrRootFolder:
    return LidarrRootFolder(
        lidarr_id=raiz.lidarr_id,
        name=raiz.name,
        path=montaje,
        path_lower=path_key(montaje) if montaje else None,
        source_path=raiz.source_path,
        fetched_at=ahora,
    )


def _parse_write_audio_tags(raw: str | None) -> WriteAudioTags | None:
    if raw is None:
        return None
    try:
        return WriteAudioTags(raw)
    except ValueError:
        log.warning(
            "Lidarr reported an unknown writeAudioTags value: %r. It is kept unknown",
            raw,
        )
        return None


def _as_int(raw: str | int | None) -> int | None:
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        log.warning("Lidarr reported a non numeric colonReplacementFormat: %r", raw)
        return None


async def refresh_own_folder_overlap(session: AsyncSession) -> bool:
    cruces = await asyncio.to_thread(own_folder_overlaps)
    if not cruces:
        await clear_message(session, MESSAGE_OWN_FOLDER_OVERLAP)
        return False
    await raise_message(
        session,
        MESSAGE_OWN_FOLDER_OVERLAP,
        level=MessageLevel.ERROR,
        detail={
            "overlaps": [{"folder": propia, "root": raiz} for propia, raiz in cruces]
        },
    )
    return True


async def current() -> LidarrConfig | None:
    async with session_scope() as session:
        return await session.get(LidarrConfig, _ROW_ID)


async def retire_old_mount(
    session: AsyncSession,
    source_path: str,
    antes: str | None,
    despues: str | None,
    *,
    motivo: str | None,
) -> int:
    if not antes or not despues or path_key(antes) == path_key(despues):
        return 0
    if motivo is not None:
        log.warning(
            "Root folder %r moved from %r to %r, but the new place cannot be used (%s): nothing under the old one is marked missing",
            source_path,
            antes,
            despues,
            motivo,
        )
        return 0
    clave = path_key(antes)
    filas = list(
        await session.scalars(
            select(File).where(
                File.status == FileStatus.PRESENT,
                (File.path_lower == clave)
                | File.path_lower.startswith(f"{clave}/", autoescape=True),
            )
        )
    )
    for fila in filas:
        fila.status = FileStatus.MISSING
        fila.missing_scans = 1
    if filas:
        log.info(
            "Root folder %r moved from %r to %r: %d file(s) under the old place marked missing, for the reconciliation to match by hash",
            source_path,
            antes,
            despues,
            len(filas),
        )
    return len(filas)


def _look_at_mounts(montajes: Iterable[str | None]) -> dict[str, str | None]:
    own_roots_apart()
    return {
        path_key(montaje): root_unavailable(montaje) for montaje in montajes if montaje
    }


async def _assign_mounts(
    session: AsyncSession,
    cambios: list[tuple[LidarrRootFolder, str | None]],
    caidos: Mapping[str, str | None],
) -> int:
    movidas = [
        (fila, fila.path, montaje) for fila, montaje in cambios if fila.path != montaje
    ]
    for fila, _antes, _montaje in movidas:
        fila.path = fila.path_lower = None
    await session.flush()
    for fila, antes, montaje in movidas:
        if antes and path_key(antes) not in caidos and (not is_own_root(antes)):
            await retire_old_mount(
                session,
                fila.source_path,
                antes,
                montaje,
                motivo=caidos[path_key(montaje)] if montaje else None,
            )
        fila.path = montaje
        fila.path_lower = path_key(montaje) if montaje else None
    return len(movidas)


async def resolve_stored_roots() -> int:
    filas = await root_folders()
    montajes = {
        path_key(fila.source_path): await asyncio.to_thread(
            resolve_root_mapping, fila.source_path
        )
        for fila in filas
    }
    vistas = {
        path_key(fila.source_path): LidarrRootFolderInfo(
            lidarr_id=fila.lidarr_id,
            name=fila.name,
            path=fila.source_path,
            source_path=fila.source_path,
            accessible=None,
            free_space=None,
        )
        for fila in filas
    }
    montajes = _resolve_mount_collisions(montajes, vistas)
    caidos = await asyncio.to_thread(_look_at_mounts, montajes.values())
    async with session_scope() as session:
        cambios = [
            (fila, montajes.get(path_key(fila.source_path)))
            for fila in await session.scalars(select(LidarrRootFolder))
        ]
        for fila, montaje in cambios:
            if fila.path != montaje:
                log.info(
                    "Root folder %r now resolves to %r (was %r)",
                    fila.source_path,
                    montaje,
                    fila.path,
                )
        cambiadas = await _assign_mounts(session, cambios, caidos)
    await _persist_resolved_pairs(montajes, {path_key(f.source_path): f for f in filas})
    return cambiadas


async def _persist_resolved_pairs(
    montajes: dict[str, str | None],
    filas: Mapping[str, LidarrRootFolder | LidarrRootFolderInfo],
) -> None:
    settings = get_app_settings()
    actuales = [
        [str(par[0]), str(par[1])]
        for par in settings.path_mappings
        if isinstance(par, list | tuple) and len(par) == 2
    ]
    conservados = [
        par
        for par in actuales
        if path_key(par[0]) != path_key(par[1]) or path_key(par[0]) in filas
    ]
    invalidos: list[tuple[str, str, str]] = []
    for par in conservados:
        motivo = setting_problem("path_mappings", [par])
        if motivo is not None:
            log.warning(
                "Stored root mapping %r -> %r is not valid and was removed: %s",
                par[0],
                par[1],
                motivo,
            )
            invalidos.append((par[0], par[1], motivo))
    conservados = [
        par for par in conservados if setting_problem("path_mappings", [par]) is None
    ]
    retirados = [par for par in actuales if par not in conservados]
    existentes = {path_key(par[0]) for par in conservados}
    nuevos: list[list[str]] = []
    for clave, montaje in montajes.items():
        fila = filas.get(clave)
        if fila is None or not montaje or clave in existentes:
            continue
        par = [fila.source_path, montaje]
        problema = setting_problem("path_mappings", [*conservados, *nuevos, par])
        if problema is not None:
            log.warning(
                "Root folder %r is not stored as a write boundary: %s",
                fila.source_path,
                problema,
            )
            continue
        nuevos.append(par)
    if not nuevos and (not retirados):
        return
    if nuevos:
        log.info(
            "Storing %d resolved root mapping(s), so they become part of the write boundary: %s",
            len(nuevos),
            ", ".join((f"{origen!r} -> {destino!r}" for origen, destino in nuevos)),
        )
    if retirados:
        log.info(
            "Removing %d root mapping(s) of root folders Lidarr no longer declares: %s",
            len(retirados),
            ", ".join((repr(origen) for origen, _destino in retirados)),
        )
    async with session_scope() as session:
        await save_app_settings(
            session, {"path_mappings": [*conservados, *nuevos]}, check_own_folders=False
        )
        await report_discarded_roots(session)
        if invalidos:
            await report_removed_mappings(session, invalidos)


async def root_folders() -> list[LidarrRootFolder]:
    async with session_scope() as session:
        filas = await session.scalars(
            select(LidarrRootFolder).order_by(LidarrRootFolder.path)
        )
        return list(filas)


ProblemKind = Literal["unknown", "invalid", "taken", "missing"]


@dataclass(frozen=True)
class MappingProblem:
    kind: ProblemKind
    reason: str


@dataclass(frozen=True)
class FoldersCheck:
    rows: list[LidarrRootFolder]
    pairs: list[list[str]]
    own_folders: list[str] | None
    problem: MappingProblem | None = None
    missing: Mapping[int, str] = field(default_factory=dict)

    @property
    def rejection(self) -> MappingProblem | None:
        if self.problem is not None:
            return self.problem
        return next((MappingProblem("missing", r) for r in self.missing.values()), None)


def _own_folders_clean(folders: list[str]) -> list[str]:
    limpias = (
        ruta.rstrip("/") or ruta[:1] for ruta in (folder.strip() for folder in folders)
    )
    return list(dict.fromkeys((ruta for ruta in limpias if ruta)))


async def check_folders(
    rows: list[LidarrRootFolder],
    destinations: Mapping[int, str],
    own_folders: list[str] | None = None,
) -> FoldersCheck:
    vistas = [
        LidarrRootFolder(
            lidarr_id=fila.lidarr_id,
            name=fila.name,
            source_path=fila.source_path,
            path=fila.path,
        )
        for fila in rows
    ]
    pares = [list(par) for par in get_app_settings().path_mappings if len(par) == 2]
    propias = None if own_folders is None else _own_folders_clean(own_folders)

    def rechazo(kind: ProblemKind, reason: str) -> FoldersCheck:
        return FoldersCheck(vistas, pares, propias, MappingProblem(kind, reason))

    nuevas: list[LidarrRootFolder] = []
    for lidarr_id, escrito in destinations.items():
        vista = next((v for v in vistas if v.lidarr_id == lidarr_id), None)
        if vista is None:
            return rechazo(
                "unknown", "That root folder is not one of the ones Lidarr declares."
            )
        destino = escrito.strip()
        if not destino:
            return rechazo("invalid", "localPath cannot be empty.")
        clave = path_key(vista.source_path)
        pares = [par for par in pares if path_key(str(par[0])) != clave]
        pares.append([vista.source_path, destino])
        vista.path = destino
        nuevas.append(vista)
    cambio: dict[str, Any] = {}
    if destinations:
        cambio["path_mappings"] = pares
    if propias is not None:
        cambio["own_root_folders"] = propias
    for campo, valor in cambio.items():
        problema = setting_problem(campo, valor)
        if problema is not None:
            return rechazo("invalid", problema)
    for vista in nuevas:
        for otra in vistas:
            if otra is vista or not otra.path or (not vista.path):
                continue
            if path_key(otra.path) == path_key(vista.path):
                return rechazo(
                    "taken",
                    f"{vista.path} is already where {otra.source_path} is mounted. Two root folders cannot be the same folder: everything under one of them would be looked for under the other, and its files would come out as uncataloged.",
                )
    problema = own_folders_text_problem(cambio)
    if problema is not None:
        return rechazo("invalid", problema)
    cambian = {path_key(vista.source_path) for vista in nuevas}
    resto = [par for par in pares if path_key(str(par[0])) not in cambian]
    for hasta, ruta in enumerate(propias or [], start=1):
        assert propias is not None
        problema = await asyncio.to_thread(
            own_folders_resolved_problem,
            {"path_mappings": resto, "own_root_folders": propias[:hasta]},
        )
        if problema is not None:
            return rechazo("missing", problema)
        if (
            await asyncio.to_thread(presencia.presence, ruta)
            is not presencia.Presence.DIR
        ):
            return rechazo("missing", unusable_folder_reason(ruta))
    sin_carpeta: dict[int, str] = {}
    for vista in nuevas:
        assert vista.path is not None
        suyo = {**cambio, "path_mappings": [[vista.source_path, vista.path]]}
        if (
            await asyncio.to_thread(own_folders_resolved_problem, suyo) is not None
            or await asyncio.to_thread(presencia.presence, vista.path)
            is not presencia.Presence.DIR
        ):
            sin_carpeta[vista.lidarr_id] = unusable_folder_reason(vista.path)
    return FoldersCheck(vistas, pares, propias, missing=sin_carpeta)
