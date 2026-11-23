from __future__ import annotations
import os
from pathlib import Path
from typing import Any
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.registro import get_logger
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


async def shelves(session: AsyncSession) -> list[dict[str, Any]]:
    filas = list(await session.scalars(select(ForeignFile).order_by(ForeignFile.path)))
    if not filas:
        return []
    extras = await _extras_de_lidarr(session)
    por_carpeta: dict[str, list[ForeignFile]] = {}
    for fila in filas:
        por_carpeta.setdefault(fila.folder_lower, []).append(fila)
    estantes = []
    for carpeta, contenido in por_carpeta.items():
        estantes.append(
            {
                "folder": str(Path(contenido[0].path).parent),
                "state": _estado((cuenta := (await _cuenta_audio(session, carpeta)))),
                "audio": cuenta,
                "files": [
                    {
                        "id": item.id,
                        "name": Path(item.path).name,
                        "extension": item.extension,
                        "size": item.size,
                        "detected_at": item.detected_at.isoformat(),
                        "lidarr_extra": item.extension in extras,
                    }
                    for item in contenido
                ],
            }
        )
    estantes.sort(
        key=lambda item: (_ORDEN.index(item["state"]), item["folder"].lower())
    )
    return estantes


async def _cuenta_audio(session: AsyncSession, carpeta: str) -> dict[str, int]:
    from app.db.models import File

    prefijo = f"{carpeta}/"
    filas = await session.execute(
        select(File.status, func.count())
        .where(
            File.path_lower.startswith(prefijo, autoescape=True),
            func.instr(func.substr(File.path_lower, len(prefijo) + 1), "/") == 0,
        )
        .group_by(File.status)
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


async def _extras_de_lidarr(session: AsyncSession) -> frozenset[str]:
    from app.db.models import LidarrConfig

    fila = await session.scalar(select(LidarrConfig))
    if fila is None or not fila.import_extra_files or (not fila.extra_file_extensions):
        return frozenset()
    return frozenset(
        (
            item.strip().lower().lstrip(".")
            for item in fila.extra_file_extensions.split(",")
            if item.strip()
        )
    )
