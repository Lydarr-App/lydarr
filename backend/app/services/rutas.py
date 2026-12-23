from __future__ import annotations
import functools
import os
import re
import shutil
import stat
from collections.abc import Callable, Sequence
from pathlib import Path, PurePosixPath
from app.core.registro import get_logger
from app.core.settings_store import AppSettings, get_app_settings
from app.services import presencia

log = get_logger("PathGuard")
_NULL_BYTE = "\x00"


class PathValidationError(ValueError):
    pass


def _es_carpeta(ruta: str) -> bool:
    return presencia.presence(ruta) is presencia.Presence.DIR


def translate_from_lidarr(
    path: str, *, pairs: Sequence[tuple[str, str]] | None = None
) -> str:
    candidatos = translation_pairs() if pairs is None else tuple(pairs)
    par = pair_for(path, candidatos)
    if par is None:
        en_la_raiz = next((t for s, t in candidatos if not s.rstrip("/")), None)
        if en_la_raiz is None:
            return path
        return f"{en_la_raiz.rstrip('/')}{os.path.normpath(path)}"
    source, target = par
    resto = _relative_to_prefix(path, source)
    destino = target.rstrip("/")
    if not resto:
        return destino or "/"
    return f"{destino}/{resto}"


def sort_pairs(pairs: Sequence[tuple[str, str]]) -> list[tuple[str, str]]:
    return sorted(pairs, key=lambda par: len(par[0].rstrip("/")), reverse=True)


def pair_for(path: str, pairs: Sequence[tuple[str, str]]) -> tuple[str, str] | None:
    for par in sort_pairs(pairs):
        if par[0].rstrip("/") and _relative_to_prefix(path, par[0]) is not None:
            return par
    return None


def translation_pairs(
    settings: AppSettings | None = None,
) -> tuple[tuple[str, str], ...]:
    if settings is None:
        settings = get_app_settings()
    pares: list[tuple[str, str]] = []
    vistos: set[str] = set()
    descartadas: list[object] = []
    for entrada in settings.path_mappings:
        if not isinstance(entrada, list | tuple) or len(entrada) != 2:
            descartadas.append(entrada)
            continue
        origen, destino = entrada
        if (
            not isinstance(origen, str)
            or not isinstance(destino, str)
            or (not origen.rstrip("/"))
        ):
            descartadas.append(entrada)
            continue
        clave = origen.rstrip("/").lower()
        if clave in vistos:
            descartadas.append(entrada)
            continue
        vistos.add(clave)
        pares.append((origen, destino))
    if descartadas:
        log.warning(
            "Ignoring %d unusable path mappings: %r", len(descartadas), descartadas
        )
    return tuple(pares)


def _normalizado(ruta: str) -> str:
    return os.path.normpath(ruta)


def resolve_root_mapping(
    source_path: str, *, exists: Callable[[str], bool] | None = None
) -> str | None:
    comprobar = exists if exists is not None else _es_carpeta
    if _NULL_BYTE in source_path:
        log.warning("Refusing a Lidarr root path with a null byte: %r", source_path)
        return None
    origen = _normalizado(source_path.rstrip("/") or "/")
    if ".." in PurePosixPath(origen).parts or origen == "/":
        log.warning(
            "Refusing a Lidarr root path that climbs out of its place: %r", source_path
        )
        return None
    for par_origen, par_destino in sort_pairs(translation_pairs()):
        candidato = _normalizado(
            translate_from_lidarr(origen, pairs=((par_origen, par_destino),))
        )
        if candidato != origen and comprobar(candidato):
            return candidato
    if comprobar(origen):
        return origen
    log.warning(
        "Could not work out where the Lidarr root %r is mounted from Lydarr",
        source_path,
    )
    return None


def root_of(
    path: str | os.PathLike[str], *, roots: Sequence[str] | None = None
) -> str | None:
    if roots is None:
        roots = local_roots()
    clave = path_key(path)
    if not clave:
        return None
    for raiz in sorted(roots, key=lambda item: len(item.rstrip("/")), reverse=True):
        recortada = raiz.rstrip("/")
        if not recortada:
            continue
        if is_under(clave, path_key(recortada)):
            return recortada
    return None


def link_below_root(path: str | os.PathLike[str]) -> Path | None:
    raiz = root_of(path)
    if raiz is None:
        return None
    actual = Path(raiz)
    for parte in Path(str(path)[len(raiz) :].lstrip("/")).parent.parts:
        actual = actual / parte
        if actual.is_symlink():
            return actual
    return None


def comparable_forms(path: str | os.PathLike[str]) -> set[str]:
    declarada = path_key(str(path).rstrip("/"))
    if not declarada:
        return set()
    return {declarada, path_key(os.path.realpath(str(path)))}


def _formas(path: str | os.PathLike[str], resolver: bool) -> set[str]:
    if resolver:
        return comparable_forms(path)
    declarada = path_key(str(path).rstrip("/"))
    return {declarada} if declarada else set()


def unusable_folder_reason(folder: str) -> str:
    return f"{folder} is not a folder Lydarr can use: it is not in this container, or it leads to Lydarr's own data or to a folder Lidarr manages. Mount it, or check the path."


def _se_cruzan(una: set[str] | frozenset[str], otra: set[str] | frozenset[str]) -> bool:
    return _contiene(una, otra) or _contiene(otra, una)


def _contiene(
    fuera: set[str] | frozenset[str], dentro: set[str] | frozenset[str]
) -> bool:
    return any((is_under(d, f) for f in fuera for d in dentro))


def own_folder_problem(
    folder: str, settings: AppSettings | None = None, *, resolver: bool = True
) -> str | None:
    carpeta = _formas(folder, resolver)
    if not carpeta:
        return None
    for _origen, destino in translation_pairs(settings):
        raiz = destino.rstrip("/")
        if not raiz:
            continue
        formas_raiz = _formas(raiz, resolver)
        if _contiene(formas_raiz, carpeta):
            return f"{folder} is inside {raiz}, which Lidarr already manages. A folder of your own has to be somewhere Lidarr does not know about — inside one of its root folders, Lidarr's catalogue is what decides."
        if _contiene(carpeta, formas_raiz):
            return f"{folder} contains {raiz}, which Lidarr manages. A folder of your own cannot hold one of Lidarr's root folders: what Lydarr does with your collection would reach Lidarr's files. Declare a folder beside it instead."
    return lydarr_data_within(folder, resolver=resolver)


def nested_own_folder(
    folders: Sequence[str], *, resolver: bool = True
) -> tuple[str, str] | None:
    formas = [(c, _formas(c, resolver)) for c in folders if isinstance(c, str)]
    for interior, de_dentro in formas:
        for exterior, de_fuera in formas:
            if de_dentro & de_fuera:
                continue
            if not _contiene(de_fuera, de_dentro):
                continue
            if resolver:
                return (
                    interior,
                    f"{interior} is inside another of your own folders once links are followed: everything under it is already part of your collection. Keep only the outer one.",
                )
            return (
                interior,
                f"{interior} is inside {exterior}, which is already one of your own folders: everything under it is already part of your collection. Keep only the outer one.",
            )
    return None


def own_folder_offerable(folder: str) -> bool:
    if own_folder_problem(folder) is not None:
        return False
    carpeta = comparable_forms(folder)
    for propia in own_roots():
        formas = comparable_forms(propia)
        if carpeta & formas:
            continue
        if _se_cruzan(carpeta, formas):
            return False
    return True


def lydarr_own_paths() -> tuple[Path, ...]:
    from app.core.config import get_settings

    contenedor = get_settings()
    return (
        contenedor.config_dir,
        contenedor.database_path,
        contenedor.backups_path,
        contenedor.frontend_dir,
        _CODIGO,
    )


_CODIGO = Path(__file__).resolve().parents[1]


def lydarr_data_within(
    folder: str | os.PathLike[str], *, resolver: bool = True
) -> str | None:
    carpeta = _formas(folder, resolver)
    if not carpeta:
        return None
    for propia in lydarr_own_paths():
        if _se_cruzan(_formas(propia, resolver), carpeta):
            return f"{folder} overlaps {propia}, where Lydarr keeps its own data. A music folder has to sit beside Lydarr's configuration, not around it or inside it."
    return None


def lidarr_root_within(folder: str | os.PathLike[str]) -> str | None:
    carpeta = comparable_forms(folder)
    if not carpeta:
        return None
    for _origen, destino in translation_pairs():
        raiz = destino.rstrip("/")
        if raiz and _contiene(carpeta, comparable_forms(raiz)):
            return raiz
    return None


def local_roots() -> list[str]:
    return _sane_roots(_candidatas_locales())


def _candidatas_locales() -> list[object]:
    return [
        *(destino for _origen, destino in translation_pairs()),
        *get_app_settings().own_root_folders,
    ]


def discarded_roots() -> list[str]:
    return [repr(item) for item in _sanear(_candidatas_locales())[1]]


_DESCARTES_DICHOS: set[tuple[str, ...]] = set()


def _sanear(
    candidatas: Sequence[object], *, sin_datos: bool = True
) -> tuple[list[str], list[object]]:
    vistas: list[str] = []
    claves: dict[str, str] = {}
    descartadas: list[object] = []
    for candidata in candidatas:
        if not isinstance(candidata, str):
            descartadas.append(candidata)
            continue
        cruda = candidata.strip()
        if (
            not cruda
            or not cruda.startswith("/")
            or _NULL_BYTE in cruda
            or (".." in PurePosixPath(cruda).parts)
        ):
            if cruda:
                descartadas.append(candidata)
            continue
        limpia = _normalizado(cruda).rstrip("/")
        if not limpia or (sin_datos and touches_lydarr_data(limpia)):
            descartadas.append(candidata)
            continue
        clave = path_key(limpia)
        if clave in claves:
            if claves[clave] != limpia:
                descartadas.append(candidata)
            continue
        claves[clave] = limpia
        vistas.append(limpia)
    return (vistas, descartadas)


def case_twin_problem(rutas: Sequence[object]) -> str | None:
    vistas: dict[str, str] = {}
    for ruta in rutas:
        if not isinstance(ruta, str) or not ruta.strip():
            continue
        limpia = _normalizado(ruta.strip())
        clave = path_key(limpia)
        otra = vistas.setdefault(clave, limpia)
        if otra != limpia:
            return f"{otra} and {limpia} differ only in letter case. Lydarr compares folders without case, and on most filesystems these are two different folders: rename one of them."
    return None


def _sane_roots(candidatas: Sequence[object]) -> list[str]:
    vistas, descartadas = _saneadas(candidatas)
    huella = tuple((repr(item) for item in descartadas))
    if not descartadas:
        _DESCARTES_DICHOS.clear()
    elif huella not in _DESCARTES_DICHOS:
        _DESCARTES_DICHOS.add(huella)
        log.warning(
            "Ignoring %d unusable root folder(s): %s",
            len(descartadas),
            ", ".join((repr(item) for item in descartadas)),
        )
    return vistas


def _saneadas(candidatas: Sequence[object]) -> tuple[list[str], list[object]]:
    try:
        clave = (tuple(candidatas), lydarr_own_paths())
        hash(clave)
    except TypeError:
        return _sanear(candidatas)
    vistas, descartadas = _sanear_recordado(*clave)
    return (list(vistas), list(descartadas))


@functools.lru_cache(maxsize=32)
def _sanear_recordado(
    candidatas: tuple[object, ...], _propias: tuple[Path, ...]
) -> tuple[tuple[str, ...], tuple[object, ...]]:
    vistas, descartadas = _sanear(candidatas)
    return (tuple(vistas), tuple(descartadas))


def touches_lydarr_data(raiz: str) -> bool:
    carpeta = _formas_de_raiz(raiz)
    return any((_se_cruzan(formas, carpeta) for formas in _formas_de_lydarr()))


@functools.lru_cache(maxsize=64)
def _formas_de_raiz(raiz: str) -> frozenset[str]:
    return frozenset(comparable_forms(raiz))


def _formas_de_lydarr() -> tuple[frozenset[str], ...]:
    return tuple((_formas_de_raiz(str(ruta)) for ruta in lydarr_own_paths()))


def warm_roots() -> None:
    local_roots()
    own_roots_apart()


_APARTADAS: dict[str, list[str]] = {}


def own_roots() -> list[str]:
    return [
        limpia
        for raiz in get_app_settings().own_root_folders
        if (limpia := str(raiz).strip())
    ]


def own_roots_apart() -> list[str]:
    settings = get_app_settings()
    clave = repr((settings.own_root_folders, translation_pairs(settings)))
    guardadas = _APARTADAS.get(clave)
    if guardadas is None:
        guardadas = _calcular_apartadas(settings)
        if len(_APARTADAS) >= _MAX_APARTADAS:
            _APARTADAS.clear()
        _APARTADAS[clave] = guardadas
    return list(guardadas)


_MAX_APARTADAS = 16


def _calcular_apartadas(settings: AppSettings) -> list[str]:
    propias = _sane_roots(list(settings.own_root_folders))
    cruces = _cruces(settings, propias)
    cruzadas = {propia for propia, _raiz in cruces}
    for propia, raiz in cruces:
        log.warning(
            "Own folder %s is not scanned as a collection: it overlaps the Lidarr root %s",
            propia,
            raiz,
        )
    return [propia for propia in propias if propia not in cruzadas]


def own_folder_overlaps(settings: AppSettings | None = None) -> list[tuple[str, str]]:
    settings = settings or get_app_settings()
    return _cruces(settings, _sane_roots(list(settings.own_root_folders)))


def _cruces(settings: AppSettings, propias: list[str]) -> list[tuple[str, str]]:
    de_lidarr = [
        (destino, comparable_forms(destino))
        for destino in _sanear(
            [destino for _o, destino in translation_pairs(settings)], sin_datos=False
        )[0]
    ]
    cruces: list[tuple[str, str]] = []
    for propia in propias:
        formas = comparable_forms(propia)
        cruce = next(
            (
                otra
                for otra, formas_otra in de_lidarr
                if _se_cruzan(formas, formas_otra)
            ),
            None,
        )
        if cruce is not None:
            cruces.append((propia, cruce))
    return cruces


def is_own_root(path: str | os.PathLike[str]) -> bool:
    propia = root_of(path, roots=own_roots_apart())
    if propia is None:
        return False
    de_lidarr = root_of(
        path, roots=[destino for _origen, destino in translation_pairs()]
    )
    return de_lidarr is None


def downed_roots() -> set[str]:
    return {raiz for raiz in local_roots() if root_unavailable(raiz) is not None}


def root_unavailable(
    root: str | os.PathLike[str], *, empty_is_down: bool = True
) -> str | None:
    ruta = Path(root)
    hay = presencia.presence(ruta)
    if hay is presencia.Presence.UNKNOWN:
        return f"it could not be read: {ruta}"
    if hay is not presencia.Presence.DIR:
        return f"it does not exist or is not a directory: {ruta}"
    try:
        vacia = not any(ruta.iterdir())
    except OSError as error:
        return f"it could not be read: {error}"
    if vacia and empty_is_down:
        return f"it is empty: {ruta}. If the library should have music, the mount may be down."
    return None


def path_root_unavailable(
    path: str | os.PathLike[str], *, empty_is_down: bool = True
) -> str | None:
    raiz = root_of(path)
    if raiz is None:
        return None
    return root_unavailable(raiz, empty_is_down=empty_is_down)


def is_under(clave: str, raiz: str, *, itself: bool = True) -> bool:
    base = raiz.rstrip("/")
    if clave == (base or "/"):
        return itself
    return clave.startswith(f"{base}/")


def path_key(path: str | os.PathLike[str]) -> str:
    text = str(path)
    if not text:
        return ""
    return os.path.normpath(text).lower()


def validate_within_root(
    path: str | os.PathLike[str], *, root: str | os.PathLike[str] | None = None
) -> Path:
    if root is not None:
        root_value: str | os.PathLike[str] = root
    else:
        propia = root_of(path)
        if propia is None:
            log.error(
                "Path rejected, it is not under any resolved root folder: %r", str(path)
            )
            raise PathValidationError(
                f"{path} is not under any root folder Lydarr can resolve. Check Settings, Library, Root folders."
            )
        root_value = propia
    for value in (path, root_value):
        if _NULL_BYTE in str(value):
            log.error("Path rejected, contains a null byte: %r", str(path))
            raise PathValidationError("The path contains a null byte")
    resolved = Path(path).resolve()
    resolved_root = Path(root_value).resolve()
    if not resolved.is_relative_to(resolved_root):
        log.error(
            "Path rejected, outside the library root: %r is not under %r",
            str(resolved),
            str(resolved_root),
        )
        raise PathValidationError(
            f"The path is outside the allowed root: {resolved} is not under {resolved_root}"
        )
    log.trace("Path validated inside the root: %s", resolved)
    return resolved


def _relative_to_prefix(path: str, prefix: str) -> str | None:
    normalized = os.path.normpath(path) if path else ""
    normalized_prefix = os.path.normpath(prefix) if prefix else ""
    if not normalized_prefix or normalized_prefix == "/":
        return normalized.lstrip("/")
    if normalized.lower() == normalized_prefix.lower():
        return ""
    if not normalized.lower().startswith(f"{normalized_prefix.lower()}/"):
        return None
    return normalized[len(normalized_prefix) :].lstrip("/")


_MEDIUM_FOLDER = re.compile(
    "[A-Za-z]+ \\d{1,3}|[A-Za-z0-9][A-Za-z0-9 .\\-]*[A-Za-z] \\d{2,3}"
)


def is_medium_folder(name: str) -> bool:
    return bool(_MEDIUM_FOLDER.fullmatch(name))


def album_folder_of(file_path: str | os.PathLike[str]) -> str:
    folder = Path(file_path).parent
    if is_medium_folder(folder.name):
        folder = folder.parent
    return str(folder)


class MovedButUnverified(OSError):
    def __init__(self, message: str, destination: Path) -> None:
        super().__init__(message)
        self.destination = destination


def move_verified(
    source: str | os.PathLike[str], destination: str | os.PathLike[str]
) -> None:
    validate_within_root(source)
    validate_within_root(destination)
    source, destination = (Path(source), Path(destination))
    esperado = readable_size(source)
    if esperado is None:
        raise OSError(f"{source} cannot be read, so it cannot be moved")
    shutil.move(str(source), str(destination))
    quedo = readable_size(destination)
    if quedo is None or quedo != esperado:
        detalle = (
            "nothing is there"
            if quedo is None
            else f"it measures {quedo} bytes instead of {esperado}"
        )
        if readable_size(source) is None:
            raise MovedButUnverified(
                f"moved {source} to {destination} but could not confirm it: {detalle}",
                destination,
            )
        raise OSError(f"moved {source} to {destination}, but {detalle}")
    if readable_size(source) is not None:
        raise MovedButUnverified(
            f"copied {source} to {destination} instead of moving it: the original is still readable",
            destination,
        )


def readable_size(path: Path) -> int | None:
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        estado = os.fstat(descriptor)
        if not stat.S_ISREG(estado.st_mode):
            return None
        os.read(descriptor, 1)
        return estado.st_size
    except OSError:
        return None
    finally:
        os.close(descriptor)
