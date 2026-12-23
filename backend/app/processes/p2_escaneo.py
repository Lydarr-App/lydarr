from __future__ import annotations
import asyncio
import os
import stat
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.registro import get_logger, named
from app.core.settings_store import (
    AppSettings,
    get_app_settings,
    scans_to_confirm_absence,
)
from app.db.base import utcnow
from app.db.enums import ActionType, EntityType, FileStatus, MessageLevel, RunStatus
from app.db.models import File, FileLyrics, Lyrics, Message
from app.db.session import session_scope
from app.services import carpetas_vacias, formatos, higiene, lidarr_config, presencia
from app.services.audio import (
    AudioFile,
    AudioReadError,
    ProbeResult,
    needs_rehash,
    probe_audio,
    read_audio,
)
from app.services.cambios_calidad import record_same_path
from app.services.historial import record_action
from app.services.lrc import (
    ISSUE_UNREADABLE,
    LYRIC_SUFFIXES,
    PLAIN_SUFFIX,
    acceptance_fingerprint,
    keep_acceptance_current,
    lrc_on_disk,
    lrc_path_for,
    lrc_present,
    lyric_file_for,
    read_lrc_detail,
    validate_lrc,
)
from app.services.mensajes import clear_message, raise_message
from app.services.normalizacion import normalize_text
from app.services.reciclaje import holds_marker, recycle_names
from app.services.rutas import (
    PathValidationError,
    comparable_forms,
    is_own_root,
    is_under,
    local_roots,
    own_roots_apart,
    path_key,
    root_of,
    root_unavailable,
    validate_within_root,
)
from app.services.tareas import report_progress, task_run

log = get_logger("Scanner")
TASK_NAME = "scan_library"
TASK_COLLECTION = "scan_collection"
PHASE_READING = "Reading & hashing files"
MESSAGE_ROOT_UNAVAILABLE = "library_root_unavailable"
MESSAGE_SCAN_INCOMPLETE = "scan_incomplete"
MESSAGE_MISSING_THRESHOLD = "missing_files_threshold_exceeded"
MESSAGE_ROOTS_SKIPPED = "library_roots_skipped"
MESSAGE_FORMATS_NOT_CATALOGUED = "audio_formats_not_catalogued"
MESSAGE_FOREIGN_RECYCLE_BIN = "foreign_recycle_bin"
_RUN_STATE_MESSAGES = (MESSAGE_ROOT_UNAVAILABLE, MESSAGE_SCAN_INCOMPLETE)
_LIBRARY_FINDING_MESSAGES = (MESSAGE_MISSING_THRESHOLD,)


@dataclass
class ScanResult:
    status: RunStatus
    root: str = ""
    full_scan: bool = True
    files_seen: int = 0
    files_new: int = 0
    files_updated: int = 0
    files_replaced: int = 0
    files_unchanged: int = 0
    files_missing: int = 0
    read_errors: int = 0
    empty_folders_new: int = 0
    empty_folders_gone: int = 0
    empty_folders_removed: int = 0
    lrc_found: int = 0
    lrc_invalid: int = 0
    unreadable_folders: int = 0
    would_disappear: int = 0
    missing_pct: float = 0.0
    missing_root: str | None = None
    missing_root_gone: int = 0
    missing_root_total: int = 0
    missing_threshold_pct: float = 0.0
    message: str | None = None
    roots_walked: tuple[str, ...] = ()
    roots_skipped: tuple[str, ...] = ()
    scopes: tuple[str, ...] = ()
    audio_sin_configurar: dict[str, int] = field(default_factory=dict)
    foreign_bins: list[str] = field(default_factory=list)
    threshold_exceeded: bool = False
    roots_untrusted: tuple[str, ...] = ()
    skipped_detail: str | None = None

    @property
    def is_complete(self) -> bool:
        return self.status is RunStatus.COMPLETE


@dataclass
class _Walk:
    paths: list[Path] = field(default_factory=list)
    unreadable_folders: int = 0
    empty_folders: list[Path] = field(default_factory=list)
    foreign: list[Path] = field(default_factory=list)
    audio_sin_configurar: dict[str, int] = field(default_factory=dict)
    foreign_bins: list[Path] = field(default_factory=list)


async def scan_library(
    folder: str | os.PathLike[str] | Iterable[str | os.PathLike[str]] | None = None,
    *,
    accept_missing: bool = False,
) -> ScanResult:
    async with task_run(TASK_NAME) as outcome:
        result = await _scan(folder, accept_missing=accept_missing)
        outcome.report(
            result.status,
            result.message,
            root=result.root,
            full_scan=result.full_scan,
            roots_walked=list(result.roots_walked),
            roots_skipped=list(result.roots_skipped),
            roots_untrusted=list(result.roots_untrusted),
            scopes=list(result.scopes),
        )
    return result


async def scan_collection(folder: str | os.PathLike[str] | None = None) -> ScanResult:
    async with task_run([TASK_COLLECTION, TASK_NAME]) as outcome:
        result = await _scan_collection(folder)
        outcome.report(
            result.status,
            result.message,
            root=result.root,
            full_scan=False,
            scopes=list(result.scopes),
        )
    if result.status is not RunStatus.ABORTED:
        from app.processes.p3_reconciliacion import own_orphan_lyrics
        from app.services.tareas import request_lyric_import

        async with session_scope() as session:
            request_lyric_import(await own_orphan_lyrics(session))
    return result


async def _scan_collection(folder: str | os.PathLike[str] | None) -> ScanResult:
    raices = [Path(raiz) for raiz in own_roots_apart()]
    result = ScanResult(status=RunStatus.COMPLETE, full_scan=False)
    if folder is not None:
        duena = next((raiz for raiz in raices if _cuelga_de(Path(folder), raiz)), None)
        motivo = (
            None
            if duena is None
            else await _no_es_punto_de_partida(Path(folder), duena)
        )
        if duena is None or motivo is not None:
            result.status = RunStatus.ABORTED
            result.message = motivo or f"{folder} is not one of your own folders."
            return await _cerrar_coleccion(result)
        tramos = [(duena, Path(os.path.normpath(folder)))]
    else:
        tramos = [(raiz, raiz) for raiz in raices]
    alcances: list[str] = []
    for raiz, alcance in tramos:
        motivo = root_unavailable(raiz)
        if motivo is not None:
            log.info("Own folder %s not scanned: %s", raiz, motivo)
            continue
        alcances.append(str(alcance))
        await _scan_one(
            alcance,
            result,
            accept_missing=False,
            full_scan=False,
            tarea=TASK_COLLECTION,
            retirar_vacias=False,
        )
    result.scopes = tuple(alcances)
    result.root = alcances[0] if alcances else ""
    return await _cerrar_coleccion(result)


async def _no_es_punto_de_partida(carpeta: Path, raiz: Path) -> str | None:
    if carpeta.is_symlink():
        return f"{carpeta} is a link, not one of your folders."
    async with session_scope() as session:
        papelera = await lidarr_config.recycle_bin(session)
    return _excluida(carpeta, raiz, _excluded_folders(get_app_settings()), papelera)


def _cuelga_de(carpeta: Path, raiz: Path) -> bool:
    return is_under(
        path_key(os.path.realpath(carpeta)), path_key(os.path.realpath(raiz))
    )


async def _cerrar_coleccion(result: ScanResult) -> ScanResult:
    async with session_scope() as session:
        await record_action(
            session,
            ActionType.SCAN_RUN,
            detail={
                "status": result.status.value,
                "root": result.root,
                "full_scan": False,
                "collection": True,
                "files_seen": result.files_seen,
                "files_new": result.files_new,
                "files_updated": result.files_updated,
                "files_missing": result.files_missing,
                "read_errors": result.read_errors,
                "message": result.message,
            },
        )
    log.info(
        "Own collection scanned: %d files, %d new, %d missing",
        result.files_seen,
        result.files_new,
        result.files_missing,
    )
    return result


async def _scan(
    folder: str | os.PathLike[str] | None, *, accept_missing: bool
) -> ScanResult:
    carpetas = _como_lista(folder)
    if carpetas:
        return await _scan_targeted(carpetas, accept_missing=accept_missing)
    return await _scan_all_roots(accept_missing=accept_missing)


def _como_lista(
    folder: str | os.PathLike[str] | Iterable[str | os.PathLike[str]] | None,
) -> list[str | os.PathLike[str]]:
    if folder is None:
        return []
    if isinstance(folder, str | os.PathLike):
        return [folder]
    vistas: dict[str, str | os.PathLike[str]] = {}
    for item in folder:
        vistas.setdefault(path_key(item), item)
    return list(vistas.values())


def _identidad(carpeta: str | os.PathLike[str]) -> tuple[int, int] | None:
    try:
        datos = os.stat(carpeta)
    except OSError:
        return None
    return (datos.st_dev, datos.st_ino)


def _ya_recorrida(scope: Path, recorridas: set[tuple[int, int]]) -> bool:
    return any(
        (_identidad(carpeta) in recorridas for carpeta in (scope, *scope.parents))
    )


async def _scan_targeted(
    folders: list[str | os.PathLike[str]], *, accept_missing: bool
) -> ScanResult:
    settings = get_app_settings()
    async with session_scope() as session:
        papelera = await lidarr_config.recycle_bin(session)
    excluidas = _excluded_folders(settings)
    result = ScanResult(status=RunStatus.COMPLETE, full_scan=False)
    alcances: list[str] = []
    recorridas: set[tuple[int, int]] = set()
    ultimo_fallo: ScanResult | None = None
    rechazadas: list[str] = []
    for carpeta in sorted(folders, key=lambda item: path_key(item).count("/")):
        propia = root_of(carpeta)
        if propia is None:
            ultimo_fallo = ScanResult(
                status=RunStatus.ABORTED,
                message=f"{carpeta} is not under any root folder Lydarr can resolve.",
            )
            log.warning("Targeted scope %s skipped: %s", carpeta, ultimo_fallo.message)
            continue
        root = Path(propia)
        motivo = _excluida(Path(carpeta), root, excluidas, papelera)
        if motivo is not None:
            log.warning("Targeted scope %s not scanned: %s", carpeta, motivo)
            rechazadas.append(str(carpeta))
            continue
        scope, failure = _resolve_scope(root, carpeta)
        if failure is not None:
            log.warning("Targeted scope %s skipped: %s", carpeta, failure.message)
            ultimo_fallo = failure
            continue
        assert scope is not None
        if _ya_recorrida(scope, recorridas):
            log.debug("Targeted scope %s already walked within another one", scope)
            continue
        alcances.append(str(scope))
        identidad = _identidad(scope)
        if identidad is not None:
            recorridas.add(identidad)
        await _scan_one(scope, result, accept_missing=accept_missing, full_scan=False)
    if not alcances and rechazadas and (ultimo_fallo is None):
        return ScanResult(
            status=RunStatus.ABORTED,
            full_scan=False,
            message=f"Nothing was scanned: the folder is Lidarr's recycle bin or an excluded folder ({rechazadas[0]}).",
        )
    if not alcances:
        fallo = ultimo_fallo or ScanResult(
            status=RunStatus.ABORTED,
            message="No folder was given to scan, so there is nothing to walk.",
        )
        fallo.full_scan = False
        log.error("Scan aborted without marking anything: %s", fallo.message)
        return await _finish(fallo, message_key=MESSAGE_ROOT_UNAVAILABLE)
    result.scopes = tuple(alcances)
    result.root = alcances[0]
    if ultimo_fallo is not None:
        result.status = RunStatus.INCOMPLETE
    return await _finish(result, message_key=_message_for(result))


async def _scan_all_roots(*, accept_missing: bool) -> ScanResult:
    raices = _roots_to_walk()
    if not raices:
        fallo = ScanResult(
            status=RunStatus.ABORTED,
            full_scan=True,
            message="No root folder could be resolved, so there is nothing to walk. Nothing was marked. Check Settings, Library, Root folders.",
        )
        log.error("Scan aborted without marking anything: %s", fallo.message)
        return await _finish(fallo, message_key=MESSAGE_ROOT_UNAVAILABLE)
    result = ScanResult(status=RunStatus.COMPLETE, full_scan=True)
    recorridas: list[str] = []
    omitidas: list[tuple[str, str]] = []
    for indice, raiz in enumerate(raices, start=1):
        report_progress(
            TASK_NAME,
            phase="Walking the library",
            detail=f"{raiz} ({indice} of {len(raices)})",
            step=indice,
            steps=len(raices),
        )
        scope, motivo = await _usable_root(Path(raiz))
        if motivo is not None:
            log.warning("Root %s skipped: %s", raiz, motivo)
            omitidas.append((raiz, motivo))
            continue
        assert scope is not None
        recorridas.append(raiz)
        await _scan_one(scope, result, accept_missing=accept_missing, full_scan=True)
    result.roots_walked = tuple(recorridas)
    result.roots_skipped = tuple((nombre for nombre, _motivo in omitidas))
    result.root = ", ".join(recorridas)
    if result.threshold_exceeded and result.is_complete:
        if len(recorridas) <= 1:
            result.status = RunStatus.ABORTED
            log.error("Scan aborted: %s", result.message)
        else:
            result.status = RunStatus.INCOMPLETE
            log.warning("Scan incomplete: %s", result.message)
    if omitidas and (not recorridas):
        result.status = RunStatus.ABORTED
        result.message = (
            f"None of the {len(raices)} root folders could be read. Nothing was marked."
        )
        log.error("Scan aborted without marking anything: %s", result.message)
    elif omitidas:
        if result.is_complete:
            result.status = RunStatus.INCOMPLETE
        result.skipped_detail = (
            f"{len(omitidas)} of {len(raices)} root folders were skipped, so nothing under them was marked as missing: "
            + "; ".join((f"{nombre} ({motivo})" for nombre, motivo in omitidas))
        )
        if not result.message:
            result.message = result.skipped_detail
        log.warning("Roots skipped: %s", result.skipped_detail)
    return await _finish(result, message_key=_message_for(result))


def _roots_to_walk() -> list[str]:
    todas = sorted(local_roots(), key=len, reverse=True)
    formas = {raiz: comparable_forms(raiz) for raiz in todas}
    sueltas: list[str] = []
    for raiz in reversed(todas):
        if any(
            (
                any((is_under(d, f) for f in formas[otra] for d in formas[raiz]))
                for otra in sueltas
                if otra != raiz
            )
        ):
            log.warning(
                "Root %s is inside %s, so it is not walked on its own: the outer one already covers it",
                raiz,
                next(
                    (
                        otra
                        for otra in sueltas
                        if any(
                            (is_under(d, f) for f in formas[otra] for d in formas[raiz])
                        )
                    )
                ),
            )
            continue
        sueltas.append(raiz)
    return sorted(sueltas, key=len, reverse=True)


async def _usable_root(root: Path) -> tuple[Path | None, str | None]:
    settings = get_app_settings()
    intentos = max(1, settings.root_probe_attempts)
    espera = settings.root_probe_delay_s
    motivo = "unknown"
    for intento in range(1, intentos + 1):
        scope, failure = _resolve_scope(root, None)
        if failure is None:
            if intento > 1:
                log.info("Root %s answered on attempt %d", root, intento)
            return (scope, None)
        motivo = failure.message or "unknown"
        if intento < intentos:
            log.debug(
                "Root %s did not answer on attempt %d of %d, waiting %.1f s",
                root,
                intento,
                intentos,
                espera,
            )
            await asyncio.sleep(espera)
    return (None, motivo)


async def _scan_one(
    scope: Path,
    result: ScanResult,
    *,
    accept_missing: bool,
    full_scan: bool,
    tarea: str = TASK_NAME,
    retirar_vacias: bool = True,
) -> None:
    settings = get_app_settings()
    log.info("%s scan of %s", "Full" if full_scan else "Targeted", scope)
    async with session_scope() as session:
        de_lidarr = await formatos.extensions_to_keep(session)
        papelera_de_lidarr = await lidarr_config.recycle_bin(session)
    walk = await asyncio.to_thread(
        _walk_tree,
        scope,
        frozenset(settings.audio_extensions),
        _excluded_folders(settings),
        own=is_own_root(scope),
        de_lidarr=frozenset(de_lidarr),
        papelera=papelera_de_lidarr,
    )
    papeleras = await _bins_without_present_music(walk.foreign_bins)
    sospechosas = [c for c in walk.foreign_bins if c not in papeleras]
    walk.unreadable_folders += len(sospechosas)
    for carpeta in sospechosas:
        log.warning(
            "%s holds a Lydarr recycle bin mark, but the library has music there: skipped without marking anything in it missing",
            carpeta,
        )
    result.unreadable_folders += walk.unreadable_folders
    result.foreign_bins += [str(carpeta) for carpeta in papeleras]
    for carpeta in papeleras:
        log.info("Skipped a Lydarr recycle bin not in use here: %s", carpeta)
    for extension, cuantos in walk.audio_sin_configurar.items():
        result.audio_sin_configurar[extension] = (
            result.audio_sin_configurar.get(extension, 0) + cuantos
        )
    result.files_seen += len(walk.paths)
    log.info(
        "%d audio files found in %s%s",
        len(walk.paths),
        scope,
        f", {walk.unreadable_folders} unreadable folders"
        if walk.unreadable_folders
        else "",
    )
    report_progress(
        tarea,
        phase=PHASE_READING,
        current=0,
        total=len(walk.paths),
        detail=f"{len(walk.paths)} audio files found",
    )
    stored = await _load_stored(scope)
    antes = (
        result.files_new,
        result.files_updated,
        result.files_replaced,
        result.files_unchanged,
        result.read_errors,
    )
    await _process(walk.paths, stored, result, tarea=tarea)
    nuevos, actualizados, reemplazados, iguales, errores = (
        ahora - previo
        for ahora, previo in zip(
            (
                result.files_new,
                result.files_updated,
                result.files_replaced,
                result.files_unchanged,
                result.read_errors,
            ),
            antes,
            strict=True,
        )
    )
    log.info(
        "%s: %d new, %d updated (%d replaced in place), %d unchanged, %d with read errors",
        scope,
        nuevos,
        actualizados,
        reemplazados,
        iguales,
        errores,
    )
    report_progress(tarea, phase="Checking for missing files", total=None)
    seen_keys = {path_key(path) for path in walk.paths}
    tramo_confiable = await _mark_missing(
        stored,
        seen_keys,
        result,
        scope=scope,
        full_scan=full_scan,
        accept_missing=accept_missing,
    )
    async with session_scope() as session:
        nuevas, ya_no = await carpetas_vacias.refresh(
            session, walk.empty_folders, scope=scope
        )
        await higiene.refresh(session, walk.foreign, scope=scope)
        if tramo_confiable and retirar_vacias:
            result.empty_folders_removed += await carpetas_vacias.remove_automatically(
                session, scope=scope
            )
        await carpetas_vacias.report(session)
    result.empty_folders_new += nuevas
    result.empty_folders_gone += ya_no
    if result.unreadable_folders and result.is_complete:
        result.status = RunStatus.INCOMPLETE
        result.message = f"{result.unreadable_folders} folders could not be read; no file was marked as missing."
        log.warning("Scan incomplete: %s", result.message)


def _message_for(result: ScanResult) -> str | None:
    if result.threshold_exceeded:
        return MESSAGE_MISSING_THRESHOLD
    if result.status is RunStatus.ABORTED:
        return MESSAGE_ROOT_UNAVAILABLE
    if not result.is_complete:
        return MESSAGE_SCAN_INCOMPLETE
    return None


def _resolve_scope(
    root: Path, folder: str | os.PathLike[str] | None
) -> tuple[Path | None, ScanResult | None]:
    motivo = root_unavailable(root)
    if motivo is not None:
        return (
            None,
            ScanResult(
                status=RunStatus.ABORTED,
                root=str(root),
                message=f"The library root cannot be used because {motivo}. Nothing was marked.",
            ),
        )
    if folder is None:
        return (root, None)
    try:
        validate_within_root(folder, root=root)
    except PathValidationError as error:
        return (
            None,
            ScanResult(status=RunStatus.ABORTED, root=str(root), message=str(error)),
        )
    scope = Path(os.path.normpath(os.path.join(root, folder)))
    hay = presencia.presence(scope)
    if hay is presencia.Presence.UNKNOWN:
        return (
            None,
            ScanResult(
                status=RunStatus.ABORTED,
                root=str(root),
                message=f"{scope} could not be read",
            ),
        )
    if hay is not presencia.Presence.DIR:
        log.info("Scope %s is not there any more; walking it as empty", scope)
    return (scope, None)


def _es_hueco_de_letra(stem: str, suffix: str, con_audio: set[str]) -> bool:
    if suffix not in LYRIC_SUFFIXES:
        return False
    return suffix != PLAIN_SUFFIX[1:] or stem.lower() in con_audio


NOT_A_REGULAR_FILE = "Not a regular file: it is a pipe, a device or a socket with an audio name, and Lydarr does not open it."


def _walk_tree(
    scope: Path,
    extensions: frozenset[str],
    excluded: frozenset[str],
    *,
    own: bool = False,
    de_lidarr: frozenset[str] = frozenset(),
    papelera: str | None = None,
) -> _Walk:
    walk = _Walk()
    raices = {path_key(raiz) for raiz in local_roots()}

    def on_error(error: OSError) -> None:
        if isinstance(error, FileNotFoundError):
            log.info(
                "Folder is not there any more, walked as empty: %s", error.filename
            )
            return
        walk.unreadable_folders += 1
        log.warning("Unreadable folder, skipped: %s", error)

    for dirpath, dirnames, filenames in os.walk(scope, onerror=on_error):
        if holds_marker(filenames):
            dirnames[:] = []
            walk.foreign_bins.append(Path(dirpath))
            continue
        habia = list(dirnames)
        dirnames[:] = [
            name
            for name in dirnames
            if name.lower() not in excluded
            and (not _es_la_papelera_de_lidarr(Path(dirpath) / name, papelera))
        ]
        con_audio = {
            stem.lower()
            for name in filenames
            for stem, _, ext in (name.rpartition("."),)
            if ext.lower() in extensions
        }
        for name in filenames:
            stem, _, suffix = name.rpartition(".")
            suffix = suffix.lower()
            if suffix in extensions:
                walk.paths.append(Path(dirpath) / name)
            elif suffix in de_lidarr and (not own):
                walk.audio_sin_configurar[suffix] = (
                    walk.audio_sin_configurar.get(suffix, 0) + 1
                )
            elif not own and (not _es_hueco_de_letra(stem, suffix, con_audio)):
                walk.foreign.append(Path(dirpath) / name)
        if not filenames and (not habia) and (path_key(dirpath) not in raices):
            walk.empty_folders.append(Path(dirpath))
    return walk


@dataclass(frozen=True, slots=True)
class _Stored:
    id: int
    path: str
    size: int | None
    mtime: float | None
    audio_hash: str | None
    status: FileStatus
    missing_scans: int
    has_cover: bool | None = None
    tag_year_read: bool = True
    lyric_path: str | None = None


def _excluida(
    carpeta: Path, raiz: Path, excluidas: frozenset[str], papelera: str | None
) -> str | None:
    if _es_la_papelera_de_lidarr(carpeta, papelera):
        return "it is inside Lidarr's recycle bin"
    try:
        tramo = carpeta.relative_to(raiz).parts
    except ValueError:
        tramo = carpeta.parts
    for nombre in tramo:
        if nombre.lower() in excluidas:
            return f"'{nombre}' is an excluded folder"
    return None


def _es_la_papelera_de_lidarr(carpeta: Path, papelera: str | None) -> bool:
    if not papelera:
        return False
    return is_under(path_key(carpeta), path_key(papelera))


def _excluded_folders(settings: AppSettings) -> frozenset[str]:
    nombres = {item.lower() for item in settings.excluded_folders}
    nombres |= recycle_names()
    return frozenset(nombres)


async def _load_stored(scope: Path) -> dict[str, _Stored]:
    prefix = path_key(scope)
    async with session_scope() as session:
        rows = await session.execute(
            select(
                File.id,
                File.path,
                File.path_lower,
                File.size,
                File.mtime,
                File.audio_hash,
                File.status,
                File.missing_scans,
                File.has_embedded_cover,
                File.tag_year_read,
                FileLyrics.lrc_path,
            ).outerjoin(FileLyrics, FileLyrics.file_id == File.id)
        )
        return {
            path_lower: _Stored(
                id=identifier,
                path=path,
                size=size,
                mtime=mtime,
                audio_hash=audio_hash,
                status=status,
                missing_scans=missing_scans,
                has_cover=has_cover,
                tag_year_read=tag_year_read,
                lyric_path=lyric_path,
            )
            for identifier, path, path_lower, size, mtime, audio_hash, status, missing_scans, has_cover, tag_year_read, lyric_path in rows
            if is_under(path_lower, prefix)
        }


async def _process(
    paths: Sequence[Path],
    stored: dict[str, _Stored],
    result: ScanResult,
    *,
    tarea: str = TASK_NAME,
) -> None:
    settings = get_app_settings()
    limiter = asyncio.Semaphore(max(1, settings.scan_workers))
    batch_size = max(1, settings.scan_commit_batch_size)
    leidos = 0

    async def _leer_y_contar(path: Path) -> _Outcome:
        nonlocal leidos
        outcome = await _read_one(path, stored, limiter)
        leidos += 1
        report_progress(
            tarea,
            phase=PHASE_READING,
            current=leidos,
            total=len(paths),
            detail=path.parent.name,
        )
        return outcome

    for start in range(0, len(paths), batch_size):
        chunk = paths[start : start + batch_size]
        outcomes = await asyncio.gather(*(_leer_y_contar(path) for path in chunk))
        await _store_batch(outcomes, stored, result)


@dataclass(frozen=True, slots=True)
class _Outcome:
    path: Path
    audio: AudioFile | None = None
    error: str | None = None
    unchanged: bool = False
    size: int | None = None
    mtime: float | None = None
    cover: bool | None = None
    lrc_present: bool | None = None
    year: int | None = None
    year_read: bool = False


async def _sondeo_de_cabecera(
    path: Path, limiter: asyncio.Semaphore
) -> ProbeResult | None:
    async with limiter:
        try:
            return await asyncio.to_thread(probe_audio, path)
        except AudioReadError as error:
            log.debug("Could not probe the header of %s: %s", path, error)
            return None


async def _read_one(
    path: Path, stored: dict[str, _Stored], limiter: asyncio.Semaphore
) -> _Outcome:
    try:
        stats = await asyncio.to_thread(path.stat)
    except OSError as error:
        return _Outcome(path=path, error=f"Could not look at the file: {error}")
    if not stat.S_ISREG(stats.st_mode):
        return _Outcome(path=path, error=NOT_A_REGULAR_FILE)
    previous = stored.get(path_key(path))
    already_read = previous is not None and previous.audio_hash is not None
    fallo_la_ultima_vez = (
        previous is not None and previous.status is FileStatus.READ_ERROR
    )
    if (
        already_read
        and (not fallo_la_ultima_vez)
        and (
            not needs_rehash(
                current_size=stats.st_size,
                current_mtime=stats.st_mtime,
                stored_size=previous.size,
                stored_mtime=previous.mtime,
            )
        )
    ):
        cover = previous.has_cover
        year: int | None = None
        year_read = False
        if cover is None or not previous.tag_year_read:
            sondeo = await _sondeo_de_cabecera(path, limiter)
            if sondeo is not None:
                if cover is None:
                    cover = sondeo.has_cover
                year, year_read = (sondeo.tags.year, True)
        lrc_present = await asyncio.to_thread(lrc_on_disk, path, previous.lyric_path)
        return _Outcome(
            path=path,
            unchanged=True,
            size=stats.st_size,
            mtime=stats.st_mtime,
            cover=cover,
            lrc_present=lrc_present,
            year=year,
            year_read=year_read,
        )
    async with limiter:
        try:
            audio = await asyncio.to_thread(read_audio, path)
        except AudioReadError as error:
            log.warning("Could not read %s: %s", path, error)
            return _Outcome(path=path, error=str(error))
    if already_read:
        log.debug(
            "Hash recalculated, size or mtime differed: %s -> %s",
            path.name,
            audio.audio_hash,
        )
    return _Outcome(path=path, audio=audio)


async def _store_batch(
    outcomes: Iterable[_Outcome], stored: dict[str, _Stored], result: ScanResult
) -> None:
    async with session_scope() as session:
        for outcome in outcomes:
            key = path_key(outcome.path)
            row = await _get_or_create(session, outcome.path, key, stored)
            previo = stored.get(key)
            escrita = previo.lyric_path if previo is not None else None
            if outcome.unchanged:
                row.status = FileStatus.PRESENT
                row.read_error = None
                row.last_seen_at = utcnow()
                if outcome.cover is not None:
                    row.has_embedded_cover = outcome.cover
                if outcome.year_read:
                    row.tag_year = outcome.year
                    row.tag_year_read = True
                if outcome.lrc_present is False and row.has_lrc:
                    forget_lrc(row)
                elif outcome.lrc_present and (not row.has_lrc):
                    _check_lrc(
                        row,
                        lyric_file_for(outcome.path, escrita),
                        duration_s=row.duration_s,
                        title=row.tag_title,
                        artist=row.tag_artist,
                        result=result,
                    )
                result.files_unchanged += 1
                continue
            if outcome.error is not None:
                row.status = FileStatus.READ_ERROR
                row.read_error = outcome.error
                row.last_seen_at = utcnow()
                result.read_errors += 1
                continue
            assert outcome.audio is not None
            was_new = row.id is None or key not in stored
            antes = _calidad(row)
            reemplazado = (
                bool(row.audio_hash) and row.audio_hash != outcome.audio.audio_hash
            )
            await record_same_path(session, row, outcome.audio)
            if row.duration_suspect and (not outcome.audio.duration_suspect):
                await _buscar_al_curarse(session, row.id)
            _apply_audio(row, outcome.audio)
            _apply_lrc(row, outcome.audio, escrita, result)
            if reemplazado:
                await _reemplazo_en_su_sitio(session, row, antes, result)
            if was_new:
                result.files_new += 1
                log.debug("New: %s", outcome.path)
            else:
                result.files_updated += 1
                log.debug("Updated: %s", outcome.path)


def _calidad(row: File) -> dict[str, Any]:
    return {
        "codec": row.codec,
        "bit_depth": row.bit_depth,
        "sample_rate": row.sample_rate,
        "duration_s": row.duration_s,
    }


async def _reemplazo_en_su_sitio(
    session: AsyncSession, row: File, antes: dict[str, Any], result: ScanResult
) -> None:
    from app.processes import p4_letras

    result.files_replaced += 1
    formato = Path(row.path).suffix.lstrip(".").lower()
    await record_action(
        session,
        ActionType.FILE_REPLACED,
        entity_type=EntityType.FILE,
        entity_id=row.id,
        detail={
            "old_path": row.path,
            "new_path": row.path,
            "same_path": True,
            "old_format": formato,
            "new_format": formato,
            "old_codec": antes["codec"],
            "new_codec": row.codec,
            "old_bit_depth": antes["bit_depth"],
            "new_bit_depth": row.bit_depth,
            "old_sample_rate": antes["sample_rate"],
            "new_sample_rate": row.sample_rate,
        },
    )
    for link in await session.scalars(
        select(FileLyrics).where(FileLyrics.file_id == row.id)
    ):
        letra = await session.get(Lyrics, link.lyrics_id)
        link.duration_gap_s = (
            p4_letras.reuse_gap(letra, row.duration_s)
            if letra is not None and row.duration_s
            else None
        )
    log.info(
        "The audio of %s was replaced in place: %s %s/%s -> %s %s/%s",
        row.path,
        antes["codec"],
        antes["bit_depth"],
        antes["sample_rate"],
        row.codec,
        row.bit_depth,
        row.sample_rate,
    )


async def _get_or_create(
    session: AsyncSession, path: Path, key: str, stored: dict[str, _Stored]
) -> File:
    previous = stored.get(key)
    if previous is not None:
        row = await session.get(File, previous.id)
        if row is not None:
            return row
    row = File(path=str(path), path_lower=key)
    session.add(row)
    return row


async def _buscar_al_curarse(session: AsyncSession, file_id: int) -> None:
    lyrics_id = await session.scalar(
        select(FileLyrics.lyrics_id).where(FileLyrics.file_id == file_id)
    )
    if lyrics_id is None:
        return
    letra = await session.get(Lyrics, lyrics_id)
    if letra is not None:
        letra.checked_at = None


def _apply_audio(row: File, audio: AudioFile) -> None:
    row.path = audio.path
    row.path_lower = path_key(audio.path)
    row.audio_hash = audio.audio_hash
    row.hashed_at = utcnow()
    row.size = audio.size
    row.mtime = audio.mtime
    row.extension = audio.extension
    row.codec = audio.codec
    row.bitrate = audio.bitrate
    row.sample_rate = audio.sample_rate
    row.channels = audio.channels
    row.bit_depth = audio.bit_depth
    row.duration_s = audio.duration_s
    row.duration_suspect = audio.duration_suspect
    row.tag_title = audio.tags.title
    row.tag_artist = audio.tags.artist
    row.tag_search = normalize_text(
        " ".join(filter(None, (audio.tags.artist, audio.tags.title)))
    )
    row.tag_album = audio.tags.album
    row.tag_year = audio.tags.year
    row.tag_year_read = True
    row.tag_album_artist = audio.tags.album_artist
    row.tag_recording_mbid = audio.tags.recording_mbid
    row.tag_track_mbid = audio.tags.track_mbid
    row.tag_album_mbid = audio.tags.album_mbid
    row.has_embedded_lyrics = audio.tags.has_lyrics
    row.embedded_lyrics_junk = audio.tags.has_lyrics_junk
    row.embedded_lyrics_applied = None
    row.has_embedded_cover = audio.has_cover
    row.status = FileStatus.PRESENT
    row.read_error = None
    row.last_seen_at = utcnow()


def _apply_lrc(
    row: File, audio: AudioFile, escrita: str | None, result: ScanResult
) -> None:
    _check_lrc(
        row,
        lyric_file_for(audio.path, escrita),
        duration_s=audio.duration_s,
        title=audio.tags.title,
        artist=audio.tags.artist,
        result=result,
    )


def forget_lrc(row: File) -> None:
    row.has_lrc = False
    row.lrc_synced = None
    row.lrc_valid = None
    row.lrc_issues = None


def notice_lrc_on_disk(row: File) -> bool:
    lrc = lrc_path_for(row.path)
    if lrc_present(lrc) is not True:
        return False
    _check_lrc(
        row, lrc, duration_s=row.duration_s, title=row.tag_title, artist=row.tag_artist
    )
    return True


def _check_lrc(
    row: File,
    lrc: Path,
    *,
    duration_s: float | None,
    title: str | None,
    artist: str | None,
    result: ScanResult | None = None,
) -> None:
    detail = read_lrc_detail(lrc)
    if detail is None:
        presente = lrc_present(lrc)
        if presente is None:
            return
        if presente:
            row.has_lrc = True
            row.lrc_synced = None
            row.lrc_valid = False
            row.lrc_issues = [ISSUE_UNREADABLE]
            if result is not None:
                result.lrc_found += 1
                result.lrc_invalid += 1
        else:
            forget_lrc(row)
        return
    document = detail.document
    validation = validate_lrc(
        document,
        duration_s=duration_s,
        title=title,
        artist=artist,
        encoding_ok=detail.encoding_ok,
        line_endings_ok=detail.line_endings_ok,
    )
    row.has_lrc = True
    row.lrc_synced = document.is_synced
    row.lrc_valid = validation.valid
    row.lrc_issues = list(validation.issues) or None
    keep_acceptance_current(row, acceptance_fingerprint(detail.raw))
    if result is None:
        return
    result.lrc_found += 1
    if not validation.valid:
        result.lrc_invalid += 1


async def _reset_confirmations(stored: dict[str, _Stored], seen: set[str]) -> None:
    pendientes = [
        item.id for key, item in stored.items() if key in seen and item.missing_scans
    ]
    if not pendientes:
        return
    async with session_scope() as session:
        for file_id in pendientes:
            row = await session.get(File, file_id)
            if row is not None:
                row.missing_scans = 0
    log.info(
        "%d files that were waiting for their absence to be confirmed are back",
        len(pendientes),
    )


async def _confirm_absences(stored: dict[str, _Stored], seen: set[str]) -> None:
    umbral = scans_to_confirm_absence()
    ausentes = [
        item.id
        for key, item in stored.items()
        if key not in seen
        and item.status is FileStatus.MISSING
        and (item.missing_scans < umbral)
    ]
    if not ausentes:
        return
    async with session_scope() as session:
        for file_id in ausentes:
            row = await session.get(File, file_id)
            if row is not None:
                row.missing_scans += 1
    log.info(
        "%d absences got another confirmation, %d needed to recycle their .lrc",
        len(ausentes),
        umbral,
    )


async def _bins_without_present_music(carpetas: Sequence[Path]) -> list[Path]:
    if not carpetas:
        return []
    limpias = []
    async with session_scope() as session:
        for carpeta in carpetas:
            presente = await session.scalar(
                select(File.id)
                .where(
                    File.status == FileStatus.PRESENT,
                    File.path_lower.startswith(
                        f"{path_key(carpeta)}/", autoescape=True
                    ),
                )
                .limit(1)
            )
            if presente is None:
                limpias.append(carpeta)
    return limpias


async def _mark_missing(
    stored: dict[str, _Stored],
    seen: set[str],
    result: ScanResult,
    *,
    scope: Path,
    full_scan: bool,
    accept_missing: bool = False,
) -> bool:
    await _reset_confirmations(stored, seen)
    if result.unreadable_folders:
        return False
    ya_explicados = (FileStatus.MISSING, FileStatus.REPLACED, FileStatus.MOVED)
    gone = [
        item
        for key, item in stored.items()
        if key not in seen and item.status not in ya_explicados
    ]
    threshold = get_app_settings().missing_files_alarm_pct
    total = len(stored) or 1
    proportion = 100 * len(gone) / total if gone else 0.0
    tramo_ciego = bool(gone) and full_scan and (proportion > threshold)
    tramo_confiable = not tramo_ciego or accept_missing
    if full_scan and tramo_confiable:
        await _confirm_absences(stored, seen)
    if not gone:
        return True
    result.would_disappear += len(gone)
    if proportion > result.missing_pct:
        result.missing_pct = round(proportion, 1)
        result.missing_root = str(scope)
        result.missing_root_gone = len(gone)
        result.missing_root_total = total
    result.missing_threshold_pct = threshold
    if tramo_ciego and (not accept_missing):
        result.threshold_exceeded = True
        result.roots_untrusted = (*result.roots_untrusted, str(scope))
        result.message = f"{len(gone)} of {total} files ({proportion:.1f}%) would disappear under {scope}, above the {threshold:.1f}% threshold. **Nothing was changed there.** This usually means the mount went down mid-scan."
        log.error("Nothing marked under %s: %s", scope, result.message)
        return False
    if accept_missing and proportion > threshold:
        log.warning(
            "Marking %d of %d files (%.1f%%) as missing on the user's confirmation, above the %.1f%% threshold",
            len(gone),
            total,
            proportion,
            threshold,
        )
    async with session_scope() as session:
        for item in gone:
            row = await session.get(File, item.id)
            if row is not None:
                row.status = FileStatus.MISSING
                row.missing_scans = 1
    result.files_missing += len(gone)
    log.info(
        "%d files marked as missing (%.1f%%): %s",
        len(gone),
        proportion,
        named([item.path for item in gone]),
    )
    for item in gone:
        log.debug("Missing: %s", item.path)
    return True


_FOREIGN_BINS_LISTED = 20


async def _foreign_bins_noted(session: AsyncSession) -> set[str]:
    detalle = await session.scalar(
        select(Message.detail).where(Message.key == MESSAGE_FOREIGN_RECYCLE_BIN)
    )
    carpetas = (detalle or {}).get("folders")
    return {str(c) for c in carpetas} if isinstance(carpetas, list) else set()


async def _finish(result: ScanResult, *, message_key: str | None) -> ScanResult:
    async with session_scope() as session:
        await record_action(
            session,
            ActionType.SCAN_RUN,
            detail={
                "status": result.status.value,
                "root": result.root,
                "full_scan": result.full_scan,
                "files_seen": result.files_seen,
                "files_new": result.files_new,
                "files_updated": result.files_updated,
                "files_replaced": result.files_replaced,
                "files_unchanged": result.files_unchanged,
                "files_missing": result.files_missing,
                "read_errors": result.read_errors,
                "lrc_found": result.lrc_found,
                "lrc_invalid": result.lrc_invalid,
                "unreadable_folders": result.unreadable_folders,
                "message": result.message,
            },
        )
        level = (
            MessageLevel.ERROR
            if result.status is RunStatus.ABORTED
            else MessageLevel.WARNING
        )
        detail = {
            "detail": result.message,
            "root": result.root,
            "would_disappear": result.would_disappear or None,
            "files_total": result.files_seen or None,
            "pct": result.missing_pct or None,
            "pct_root": result.missing_root,
            "pct_gone": result.missing_root_gone or None,
            "pct_total": result.missing_root_total or None,
            "threshold_pct": result.missing_threshold_pct or None,
        }
        for key in _RUN_STATE_MESSAGES:
            if key == message_key:
                await raise_message(session, key, level=level, detail=detail)
            else:
                await clear_message(session, key)
        for key in _LIBRARY_FINDING_MESSAGES:
            if key == message_key:
                await raise_message(session, key, level=level, detail=detail)
            elif result.full_scan:
                await clear_message(session, key)
        if result.roots_skipped and result.roots_walked:
            await raise_message(
                session,
                MESSAGE_ROOTS_SKIPPED,
                level=MessageLevel.ERROR,
                detail={
                    "detail": result.skipped_detail,
                    "roots": list(result.roots_skipped),
                    "walked": list(result.roots_walked),
                },
            )
        elif result.full_scan:
            await clear_message(session, MESSAGE_ROOTS_SKIPPED)
        entera = result.full_scan and result.is_complete
        if result.foreign_bins:
            carpetas = set(result.foreign_bins)
            if not entera:
                carpetas |= await _foreign_bins_noted(session)
            await raise_message(
                session,
                MESSAGE_FOREIGN_RECYCLE_BIN,
                level=MessageLevel.WARNING,
                detail={
                    "folders": sorted(carpetas)[:_FOREIGN_BINS_LISTED],
                    "count": len(carpetas),
                },
            )
        elif entera:
            await clear_message(session, MESSAGE_FOREIGN_RECYCLE_BIN)
        faltan = formatos.merge_counts(
            await formatos.unwatched_formats(
                session, get_app_settings().audio_extensions
            ),
            result.audio_sin_configurar,
        )
        if faltan:
            await raise_message(
                session,
                MESSAGE_FORMATS_NOT_CATALOGUED,
                level=MessageLevel.WARNING,
                detail={
                    "formats": faltan,
                    "files": sum((item["files"] for item in faltan)),
                },
            )
        else:
            await clear_message(session, MESSAGE_FORMATS_NOT_CATALOGUED)
    return result


__all__ = [
    "MESSAGE_FOREIGN_RECYCLE_BIN",
    "MESSAGE_FORMATS_NOT_CATALOGUED",
    "MESSAGE_MISSING_THRESHOLD",
    "MESSAGE_ROOTS_SKIPPED",
    "MESSAGE_ROOT_UNAVAILABLE",
    "MESSAGE_SCAN_INCOMPLETE",
    "TASK_COLLECTION",
    "TASK_NAME",
    "ScanResult",
    "scan_collection",
    "scan_library",
]
