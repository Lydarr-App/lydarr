from __future__ import annotations
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings
from app.db.enums import ON_DISK
from app.db.models import ForeignFile
from app.services.rutas import is_under, path_key

log = get_logger("Hygiene")


async def refresh(
    session: AsyncSession, found: list[Path], *, scope: Path
) -> tuple[int, int]:
    vistos = {path_key(ruta): ruta for ruta in found}
    filas = list(await session.scalars(select(ForeignFile)))
    conocidos = {fila.path_lower: fila for fila in filas}
    nuevos = [ruta for clave, ruta in vistos.items() if clave not in conocidos]
    for ruta in nuevos:
        session.add(
            ForeignFile(
                path=str(ruta),
                path_lower=path_key(ruta),
                folder_lower=path_key(ruta.parent),
                extension=_extension(ruta.name),
                size=_tamano(ruta),
            )
        )
    prefijo = path_key(scope)
    se_fueron = [
        fila
        for clave, fila in conocidos.items()
        if clave not in vistos and is_under(clave, prefijo)
    ]
    for fila in se_fueron:
        await session.delete(fila)
    if nuevos or se_fueron:
        log.info(
            "Library hygiene: %d new, %d no longer there", len(nuevos), len(se_fueron)
        )
    return (len(nuevos), len(se_fueron))


def _extension(nombre: str) -> str:
    return nombre.rpartition(".")[2].lower() if "." in nombre else ""


def _tamano(ruta: Path) -> int | None:
    try:
        return os.stat(ruta).st_size
    except OSError:
        return None


NO_MUSIC = "no_music"
MUSIC_GONE = "music_gone"
ALONGSIDE_MUSIC = "alongside_music"
_ORDEN = (NO_MUSIC, MUSIC_GONE, ALONGSIDE_MUSIC)


@dataclass(frozen=True, slots=True)
class LeftOut:
    by_lidarr: int = 0
    by_name: int = 0


async def shelves(session: AsyncSession) -> tuple[list[dict[str, Any]], LeftOut]:
    filas = list(await session.scalars(select(ForeignFile).order_by(ForeignFile.path)))
    if not filas:
        return ([], LeftOut())
    juez = await _Juez.crear(session)
    estantes = []
    por_lidarr = por_nombre = 0
    for carpeta, contenido in _por_carpeta(filas).items():
        cuenta, de_lidarr, guardados = await juez.mirar(session, carpeta, contenido)
        por_lidarr += len(de_lidarr)
        por_nombre += len(guardados)
        fuera = de_lidarr | guardados
        archivos = [
            {
                "id": item.id,
                "name": Path(item.path).name,
                "extension": item.extension,
                "size": item.size,
                "detected_at": item.detected_at.isoformat(),
            }
            for item in contenido
            if item.path_lower not in fuera
        ]
        if archivos:
            estantes.append(
                {
                    "folder": str(Path(contenido[0].path).parent),
                    "state": _estado(cuenta),
                    "audio": cuenta,
                    "files": archivos,
                }
            )
    estantes.sort(
        key=lambda item: (_ORDEN.index(item["state"]), item["folder"].lower())
    )
    return (estantes, LeftOut(by_lidarr=por_lidarr, by_name=por_nombre))


async def left_out(session: AsyncSession, filas: list[ForeignFile]) -> set[str]:
    if not filas:
        return set()
    juez = await _Juez.crear(session)
    fuera: set[str] = set()
    for carpeta, contenido in _por_carpeta(filas).items():
        _, de_lidarr, guardados = await juez.mirar(session, carpeta, contenido)
        fuera |= de_lidarr | guardados
    return fuera


def _por_carpeta(filas: list[ForeignFile]) -> dict[str, list[ForeignFile]]:
    por_carpeta: dict[str, list[ForeignFile]] = {}
    for fila in filas:
        por_carpeta.setdefault(fila.folder_lower, []).append(fila)
    return por_carpeta


@dataclass(frozen=True, slots=True)
class _Juez:
    gestion: _Gestion
    raices_de_artista: frozenset[str]
    guardados: frozenset[str]

    @classmethod
    async def crear(cls, session: AsyncSession) -> _Juez:
        gestion = await _gestion_de_lidarr(session)
        guardados = frozenset(
            (nombre.lower() for nombre in get_app_settings().hygiene_kept_names)
        )
        return cls(gestion, await _carpetas_de_artista(session), guardados)

    async def mirar(
        self, session: AsyncSession, carpeta: str, contenido: list[ForeignFile]
    ) -> tuple[dict[str, int], set[str], set[str]]:
        de_artista = carpeta in self.raices_de_artista
        cuenta = await _cuenta_audio(session, carpeta, bajar=de_artista)
        if _estado(cuenta) != ALONGSIDE_MUSIC:
            return (cuenta, set(), set())
        lugar = _Lugar(
            de_artista=de_artista,
            nombre=Path(contenido[0].path).parent.name.lower(),
            audios=await _audios_de(session, carpeta)
            if self.gestion.pide_audios and (not de_artista)
            else frozenset(),
        )
        de_lidarr = {
            item.path_lower
            for item in contenido
            if self.gestion.de_lidarr(Path(item.path).name, item.extension, lugar)
        }
        guardados = {
            item.path_lower
            for item in contenido
            if item.path_lower not in de_lidarr
            and Path(item.path).name.lower() in self.guardados
        }
        return (cuenta, de_lidarr, guardados)


async def _cuenta_audio(
    session: AsyncSession, carpeta: str, *, bajar: bool = False
) -> dict[str, int]:
    from app.db.models import File

    prefijo = f"{carpeta}/"
    condiciones = [File.path_lower.startswith(prefijo, autoescape=True)]
    if not bajar:
        condiciones.append(
            func.instr(func.substr(File.path_lower, len(prefijo) + 1), "/") == 0
        )
    filas = await session.execute(
        select(File.status, func.count()).where(*condiciones).group_by(File.status)
    )
    cuenta = {"present": 0, "missing": 0}
    for estado, cuantos in filas:
        if estado in ON_DISK:
            cuenta["present"] += cuantos
        else:
            cuenta["missing"] += cuantos
    return cuenta


def _estado(cuenta: dict[str, int]) -> str:
    if cuenta["present"]:
        return ALONGSIDE_MUSIC
    if cuenta["missing"]:
        return MUSIC_GONE
    return NO_MUSIC


_KODI_ARTISTA = re.compile(
    "(folder|banner|fanart|logo|landscape|clearart|clearlogo)\\.(png|jpe?g)"
)
_KODI_ALBUM = re.compile("(folder|cover|disc|discart|back|spine)\\.(png|jpe?g)")
_IMAGEN = re.compile("(.+)\\.(png|jpe?g)")


@dataclass(frozen=True, slots=True)
class _Lugar:
    de_artista: bool
    nombre: str
    audios: frozenset[str]


class _Gestion:
    def __init__(
        self, extras: frozenset[str], escritores: dict[str, dict[str, bool]]
    ) -> None:
        self.extras = extras
        kodi = escritores.get("XbmcMetadata", {})
        roksbox = escritores.get("RoksboxMetadata", {})
        wdtv = escritores.get("WdtvMetadata", {})
        self.kodi_artista_img = kodi.get("artistImages", False)
        self.kodi_artista_nfo = kodi.get("artistMetadata", False)
        self.kodi_album_img = kodi.get("albumImages", False)
        self.kodi_album_nfo = kodi.get("albumMetadata", False)
        self.roksbox_artista_img = roksbox.get("artistImages", False)
        self.xml_de_pista = roksbox.get("trackMetadata", False) or wdtv.get(
            "trackMetadata", False
        )

    @property
    def pide_audios(self) -> bool:
        return self.xml_de_pista

    def de_lidarr(self, nombre: str, extension: str, lugar: _Lugar) -> bool:
        if extension in self.extras:
            return True
        bajo = nombre.lower()
        if lugar.de_artista:
            imagen = _IMAGEN.fullmatch(bajo)
            return bool(
                self.kodi_artista_img
                and _KODI_ARTISTA.fullmatch(bajo)
                or (self.kodi_artista_nfo and bajo == "artist.nfo")
                or (
                    self.roksbox_artista_img
                    and imagen is not None
                    and (imagen.group(1) == lugar.nombre)
                )
            )
        return bool(
            self.kodi_album_img
            and _KODI_ALBUM.fullmatch(bajo)
            or (self.kodi_album_nfo and bajo == "album.nfo")
            or (
                self.xml_de_pista
                and bajo.endswith(".xml")
                and (bajo[: -len(".xml")] in lugar.audios)
            )
        )


async def _gestion_de_lidarr(session: AsyncSession) -> _Gestion:
    from app.db.models import LidarrConfig

    fila = await session.scalar(select(LidarrConfig))
    if fila is None:
        return _Gestion(frozenset(), {})
    extras: frozenset[str] = frozenset()
    if fila.import_extra_files and fila.extra_file_extensions:
        extras = frozenset(
            (
                item.strip().lower().lstrip(".")
                for item in fila.extra_file_extensions.split(",")
                if item.strip()
            )
        )
    return _Gestion(extras, fila.metadata_writers or {})


async def _carpetas_de_artista(session: AsyncSession) -> frozenset[str]:
    from app.db.models import Artist

    return frozenset(
        (
            clave
            for clave in await session.scalars(
                select(Artist.path_lower).where(Artist.path_lower.is_not(None))
            )
            if clave
        )
    )


async def _audios_de(session: AsyncSession, carpeta: str) -> frozenset[str]:
    from app.db.models import File

    prefijo = f"{carpeta}/"
    rutas = await session.scalars(
        select(File.path_lower).where(
            File.path_lower.startswith(prefijo, autoescape=True),
            func.instr(func.substr(File.path_lower, len(prefijo) + 1), "/") == 0,
            File.status.in_(ON_DISK),
        )
    )
    return frozenset((Path(ruta).stem for ruta in rutas))
