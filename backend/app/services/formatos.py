from __future__ import annotations
import os
from typing import Any
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.registro import get_logger
from app.db.enums import ON_DISK, FileStatus
from app.db.models import File, Track
from app.services.audio import classify_quality
from app.services.mundos import World, world_of

log = get_logger("Formats")
_AUDIO_CONOCIDO = frozenset(
    {
        "flac",
        "mp3",
        "m4a",
        "ogg",
        "oga",
        "opus",
        "wav",
        "wave",
        "wma",
        "aac",
        "alac",
        "ape",
        "wv",
        "aiff",
        "aif",
        "aifc",
        "dsf",
        "dff",
        "tta",
        "shn",
        "tak",
        "als",
        "mpc",
        "mp2",
        "mpga",
        "weba",
        "m4b",
        "m4p",
        "mka",
        "ac3",
        "dts",
        "ra",
        "au",
        "amr",
        "caf",
        "spx",
    }
)


def is_known_audio(extension: str) -> bool:
    return extension.lower().lstrip(".") in _AUDIO_CONOCIDO


async def extensions_to_keep(session: AsyncSession) -> set[str]:
    return _AUDIO_CONOCIDO | await lidarr_extensions(session)


async def lidarr_extensions(session: AsyncSession) -> set[str]:
    filas = await session.scalars(
        select(Track.lidarr_file_path).where(Track.lidarr_file_path.is_not(None))
    )
    extensiones = set()
    for ruta in filas:
        sufijo = extension_of(ruta)
        if sufijo:
            extensiones.add(sufijo)
    return extensiones


def extension_of(ruta: str) -> str:
    return os.path.splitext(ruta)[1].lower().lstrip(".")


async def breakdown_by_world(session: AsyncSession) -> dict[str, Any]:
    filas = await session.execute(
        select(
            File.path,
            File.catalog_status,
            File.status,
            func.coalesce(File.extension, ""),
            func.coalesce(File.codec, ""),
            File.size,
        ).where(File.status.in_(ON_DISK))
    )
    grupos: dict[str, dict[str, dict[str, Any]]] = {
        "total": {},
        **{mundo.value: {} for mundo in World},
    }
    ilegibles = 0
    for ruta, catalogo, estado, extension, codec, tamano in filas:
        if estado is FileStatus.READ_ERROR:
            ilegibles += 1
        clave = extension or extension_of(ruta) or "?"
        for nombre in ("total", world_of(ruta, catalogo).value):
            entrada = grupos[nombre].setdefault(
                clave,
                {"extension": clave, "codecs": set(), "files": 0, "size_bytes": 0},
            )
            entrada["files"] += 1
            entrada["size_bytes"] += tamano or 0
            if codec:
                entrada["codecs"].add(codec)
    salida: dict[str, Any] = {
        nombre: _ordenar(por_extension) for nombre, por_extension in grupos.items()
    }
    salida["read_errors"] = ilegibles
    return salida


def _ordenar(por_extension: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    salida = [
        {
            "extension": item["extension"],
            "codec": " · ".join(sorted(item["codecs"])) or None,
            "files": item["files"],
            "size_bytes": item["size_bytes"],
            "quality": _grupo(item["codecs"]),
        }
        for item in por_extension.values()
    ]
    salida.sort(key=lambda item: (-item["files"], item["extension"]))
    return salida


async def unwatched_formats(
    session: AsyncSession, configuradas: tuple[str, ...]
) -> list[dict[str, Any]]:
    conocidas = set(configuradas)
    filas = await session.execute(
        select(Track.lidarr_file_path).where(Track.lidarr_file_path.is_not(None))
    )
    cuenta: dict[str, int] = {}
    for (ruta,) in filas:
        sufijo = extension_of(ruta)
        if sufijo and sufijo not in conocidas:
            cuenta[sufijo] = cuenta.get(sufijo, 0) + 1
    faltan = [
        {"extension": extension, "files": cuantos}
        for extension, cuantos in sorted(cuenta.items(), key=lambda x: (-x[1], x[0]))
    ]
    if faltan:
        log.warning(
            "Lidarr manages formats Lydarr does not catalogue: %s",
            ", ".join((f".{item['extension']} x{item['files']}" for item in faltan)),
        )
    return faltan


def _grupo(codecs: set[str]) -> str | None:
    grupos = {classify_quality(codec, None)[0].value for codec in codecs}
    return grupos.pop() if len(grupos) == 1 else None


def merge_counts(
    del_catalogo: list[dict[str, Any]], del_disco: dict[str, int]
) -> list[dict[str, Any]]:
    cuenta = {item["extension"]: item["files"] for item in del_catalogo}
    for extension, cuantos in del_disco.items():
        cuenta[extension] = max(cuenta.get(extension, 0), cuantos)
    return [
        {"extension": extension, "files": cuantos}
        for extension, cuantos in sorted(cuenta.items(), key=lambda x: (-x[1], x[0]))
    ]
