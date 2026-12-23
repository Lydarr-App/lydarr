from __future__ import annotations
import os
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from app.core.registro import get_logger
from app.core.settings_store import AppSettings, folder_name_problem, get_app_settings
from app.services import lrc, presencia
from app.services.rutas import (
    MovedButUnverified,
    PathValidationError,
    move_verified,
    own_roots,
    root_of,
    validate_within_root,
)

log = get_logger("Recycler")
_DEFAULT_FOLDER = AppSettings.__dataclass_fields__["recycle_folder_name"].default
HIDDEN_FOLDER = ".lydarr-recycle"
MARKER = ".lydarr-bin"
_MARKER_TEXT = "This folder is a Lydarr recycle bin. Lydarr skips any folder that holds this file.\n"


class RecycleError(Exception):
    def __init__(self, message: str, destination: Path | None = None) -> None:
        super().__init__(message)
        self.destination = destination


def recycle_root(library_root: str | os.PathLike[str] | None = None) -> Path:
    settings = get_app_settings()
    propias = _propias(settings)
    if propias:
        nombre = _safe_name(settings.recycle_folder_name, _DEFAULT_FOLDER)
        return Path(propias[0]) / nombre
    if library_root is None:
        raise RecycleError(
            "There is no collection folder, so the recycle bin lives in each Lidarr root folder, and none was given."
        )
    return Path(library_root) / HIDDEN_FOLDER


def recycle_bin_name() -> str:
    settings = get_app_settings()
    if _propias(settings):
        return _safe_name(settings.recycle_folder_name, _DEFAULT_FOLDER)
    return HIDDEN_FOLDER


def _propias(settings: AppSettings) -> list[str]:
    del settings
    return own_roots()


def recycle_roots() -> list[Path]:
    settings = get_app_settings()
    if _propias(settings):
        return [recycle_root()]
    from app.services.rutas import local_roots

    return [Path(raiz) / HIDDEN_FOLDER for raiz in local_roots()]


def ensure_recycle_folders() -> list[Path]:
    from app.services.rutas import root_unavailable

    creadas: list[Path] = []
    if not recycle_enabled():
        return creadas
    for papelera in recycle_roots():
        hay = presencia.presence(papelera)
        if hay is presencia.Presence.DIR:
            continue
        if hay is presencia.Presence.UNKNOWN:
            log.info("Not creating the recycle bin %s: it could not be read", papelera)
            continue
        motivo = root_unavailable(papelera.parent)
        if motivo is not None:
            log.info("Not creating the recycle bin %s: its root %s", papelera, motivo)
            continue
        try:
            papelera.mkdir()
        except OSError as error:
            log.warning("Could not create the recycle bin %s: %s", papelera, error)
            continue
        log.info("Created the recycle bin: %s", papelera)
        mark_recycle_bin(papelera)
        creadas.append(papelera)
    return creadas


def mark_recycle_bin(papelera: Path) -> None:
    try:
        with open(papelera / MARKER, "x", encoding="utf-8") as marca:
            marca.write(_MARKER_TEXT)
    except FileExistsError:
        return
    except OSError as error:
        log.warning("Could not mark the recycle bin %s: %s", papelera, error)


def mark_recycle_folders() -> None:
    if not recycle_enabled():
        return
    for papelera in recycle_roots():
        if presencia.presence(papelera) is presencia.Presence.DIR:
            mark_recycle_bin(papelera)


def holds_marker(nombres: Iterable[str]) -> bool:
    return any((nombre.lower() == MARKER for nombre in nombres))


def is_the_marker(ruta: Path, papelera: Path) -> bool:
    return ruta.parent == papelera and ruta.name.lower() == MARKER


def is_marked(carpeta: Path) -> bool:
    try:
        return holds_marker(os.listdir(carpeta))
    except OSError:
        return False


def recycle_names() -> frozenset[str]:
    settings = get_app_settings()
    return frozenset(
        {
            HIDDEN_FOLDER.lower(),
            _safe_name(settings.recycle_folder_name, _DEFAULT_FOLDER).lower(),
        }
    )


def _safe_name(value: str, fallback: str) -> str:
    if folder_name_problem(value):
        return fallback
    return value.strip().strip("/\\")


def recycle_file(
    path: str | os.PathLike[str], *, library_root: str | os.PathLike[str] | None = None
) -> Path:
    source, root, relative = _checked_source(path, library_root)
    destination = _free_name(recycle_root(root) / relative)
    try:
        validate_within_root(destination.parent, root=recycle_root(root))
    except PathValidationError as error:
        log.error("Refusing to recycle outside the library: %r", str(error))
        raise RecycleError(str(error)) from error
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        mark_recycle_bin(recycle_root(root))
        move_verified(source, destination)
    except MovedButUnverified as error:
        log.error("Recycled %s but could not confirm it: %s", source, error)
        raise RecycleError(
            f"Recycled {source} but could not confirm it: {error}", error.destination
        ) from error
    except (OSError, PathValidationError) as error:
        log.error("Could not recycle %s: %s", source, error)
        raise RecycleError(f"Could not recycle {source}: {error}") from error
    log.info("Sent to the recycle bin: %s", destination)
    return destination


def _root_or_refuse(
    root: str | os.PathLike[str] | None, path: str | os.PathLike[str]
) -> Path:
    if root is None:
        log.error("Not discarding %r: it is not under any root folder", str(path))
        raise RecycleError(f"{path} is not under any root folder Lydarr can resolve.")
    return Path(root)


def _checked_source(
    path: str | os.PathLike[str], library_root: str | os.PathLike[str] | None
) -> tuple[Path, Path, Path]:
    source = Path(path)
    root = _root_or_refuse(library_root or root_of(source), source)
    try:
        validate_within_root(source, root=root)
    except PathValidationError as error:
        log.error("Refusing to recycle something outside the library: %r", str(error))
        raise RecycleError(str(error)) from error
    hay = presencia.presence(source)
    if hay is presencia.Presence.UNKNOWN:
        log.error("Refusing to recycle something that cannot be read: %r", str(source))
        raise RecycleError(f"{source} cannot be read")
    if hay is not presencia.Presence.FILE:
        log.error(
            "Refusing to recycle something that is not a regular file: %r", str(source)
        )
        raise RecycleError(f"{source} is not a regular file")
    try:
        relative = (source.parent.resolve() / source.name).relative_to(root.resolve())
    except ValueError as error:
        log.error(
            "Refusing to recycle %r: its folder is outside the library", str(source)
        )
        raise RecycleError(f"{source} sits in a folder outside the library") from error
    return (source, root, relative)


def recycle_text(
    text: str,
    as_path: str | os.PathLike[str],
    *,
    library_root: str | os.PathLike[str] | None = None,
) -> Path:
    target = Path(as_path)
    root = _root_or_refuse(library_root or root_of(target), target)
    try:
        relative = target.parent.resolve().relative_to(root.resolve()) / target.name
        destination = _free_name(recycle_root(root) / relative)
        validate_within_root(destination.parent, root=recycle_root(root))
    except (PathValidationError, ValueError) as error:
        log.error("Refusing to keep a copy outside the recycle bin: %r", str(error))
        raise RecycleError(str(error)) from error
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        mark_recycle_bin(recycle_root(root))
        lrc.write_lrc_atomic(destination, text)
    except OSError as error:
        log.error("Could not keep a copy of %s: %s", target, error)
        raise RecycleError(f"Could not keep a copy of {target}: {error}") from error
    log.info("Kept a copy in the recycle bin: %s", destination)
    return destination


def recycle_enabled() -> bool:
    return get_app_settings().recycle_enabled


def set_aside_words() -> tuple[str, str]:
    if recycle_enabled():
        return ("set aside", "in the recycle bin")
    return ("deleted", "for good")


@dataclass(frozen=True)
class Discarded:
    to: Path | None


def discard_file(
    path: str | os.PathLike[str], *, library_root: str | os.PathLike[str] | None = None
) -> Discarded:
    if recycle_enabled():
        return Discarded(recycle_file(path, library_root=library_root))
    source, _root, _relative = _checked_source(path, library_root)
    try:
        source.unlink()
    except OSError as error:
        log.error("Could not delete %s: %s", source, error)
        raise RecycleError(f"Could not delete {source}: {error}") from error
    log.warning("Deleted for good, the recycle bin is off: %s", source)
    return Discarded(None)


def discard_text(
    text: str,
    as_path: str | os.PathLike[str],
    *,
    library_root: str | os.PathLike[str] | None = None,
) -> Path | None:
    if not recycle_enabled():
        return None
    return recycle_text(text, as_path, library_root=library_root)


@dataclass(frozen=True)
class BinContents:
    files: int
    folders: int
    unreadable: tuple[str, ...]
    bins: tuple[str, ...] = ()

    @property
    def empty(self) -> bool:
        return not self.files and (not self.folders)


def _bin_out_of_bounds(papelera: Path) -> str | None:
    from app.services.rutas import local_roots, lydarr_data_within, path_key

    raiz = str(papelera.parent)
    if path_key(raiz) not in {path_key(r) for r in local_roots()}:
        return "it is not in a library folder Lydarr can use"
    if lydarr_data_within(raiz) is not None:
        return "it touches Lydarr's own data"
    return None


def bin_contents(
    registered: Iterable[str] = (), library: Iterable[str] = ()
) -> BinContents:
    from app.services.rutas import root_unavailable

    archivos = carpetas = 0
    sin_mirar: list[str] = []
    vistas: list[str] = []
    filas = [ruta.lower() for ruta in registered]
    musica = [ruta.lower() for ruta in library]
    for papelera in recycle_roots():
        prefijo = str(papelera).lower() + os.sep
        conocida = any((ruta.startswith(prefijo) for ruta in filas))
        motivo = _bin_out_of_bounds(papelera)
        if motivo is None and papelera.is_symlink():
            motivo = "it is a link, not a folder"
        if motivo is None and root_unavailable(papelera.parent, empty_is_down=conocida):
            motivo = "its folder is not available right now"
        if motivo is None and any((ruta.startswith(prefijo) for ruta in musica)):
            motivo = "it holds files of your library"
        if motivo is not None:
            sin_mirar.append(f"{papelera} ({motivo})")
            continue
        hay = presencia.presence(papelera)
        if hay is presencia.Presence.UNKNOWN:
            sin_mirar.append(f"{papelera} (it could not be read)")
            continue
        if hay is presencia.Presence.ABSENT:
            continue
        vistas.append(str(papelera))
        try:
            for raiz, dirs, files in os.walk(papelera, onerror=_raise):
                carpetas += len(dirs)
                archivos += sum(
                    (
                        not is_the_marker(Path(raiz) / nombre, papelera)
                        for nombre in files
                    )
                )
        except OSError:
            sin_mirar.append(f"{papelera} (it could not be read)")
    return BinContents(archivos, carpetas, tuple(sin_mirar), tuple(vistas))


def empty_bins() -> int:
    borrados = 0
    for papelera in recycle_roots():
        if papelera.is_symlink():
            raise RecycleError(f"{papelera} is a link, not a folder")
        fuera = _bin_out_of_bounds(papelera)
        if fuera is not None:
            raise RecycleError(f"{papelera}: {fuera}")
        hay = presencia.presence(papelera)
        if hay is presencia.Presence.UNKNOWN:
            raise RecycleError(f"{papelera} could not be read")
        if hay is presencia.Presence.ABSENT:
            continue
        try:
            for raiz, dirs, files in os.walk(papelera, topdown=False, onerror=_raise):
                for nombre in files:
                    ruta = Path(raiz) / nombre
                    ruta.unlink()
                    borrados += not is_the_marker(ruta, papelera)
                for nombre in dirs:
                    carpeta = Path(raiz) / nombre
                    if carpeta.is_symlink():
                        carpeta.unlink()
                    else:
                        carpeta.rmdir()
            papelera.rmdir()
        except OSError as error:
            log.error("Could not empty the recycle bin %s: %s", papelera, error)
            raise RecycleError(f"Could not empty {papelera}: {error}") from error
        log.warning("Emptied and removed the recycle bin: %s", papelera)
    return borrados


def _raise(error: OSError) -> None:
    raise error


def _free_name(destination: Path) -> Path:
    tomados = _taken_names(destination.parent)
    if destination.name.lower() not in tomados:
        return destination
    stem = destination.stem
    suffix = destination.suffix
    for index in range(1, 1000):
        candidate = destination.with_name(f"{stem} ({index}){suffix}")
        if candidate.name.lower() not in tomados:
            return candidate
    raise RecycleError(f"Too many recycled versions of {destination.name}")


def _taken_names(folder: Path) -> set[str]:
    try:
        return {item.name.lower() for item in folder.iterdir()}
    except OSError:
        return set()
