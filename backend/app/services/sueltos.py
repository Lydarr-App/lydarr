from __future__ import annotations
import os
from dataclasses import dataclass
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings
from app.db.models import DiscardedFile, FileLyrics
from app.services import presencia
from app.services.formatos import is_known_audio
from app.services.lrc import lrc_on_disk, txt_path_for
from app.services.normalizacion import normalize_text
from app.services.reciclaje import holds_marker, recycle_names

log = get_logger("LyricSweep")


def _es_audio(ruta: Path, del_usuario: frozenset[str]) -> bool:
    extension = ruta.suffix.lower().lstrip(".")
    if not extension:
        return False
    return is_known_audio(extension) or extension in del_usuario


def _extensiones_del_usuario() -> frozenset[str]:
    return frozenset(get_app_settings().audio_extensions)


@dataclass(frozen=True, slots=True)
class LooseLyric:
    lrc: Path
    audio: Path | None
    ambiguo: bool = False


def _sueltos_de(carpeta: Path) -> list[tuple[Path, Path | None, bool]]:
    try:
        entradas = [p for p in carpeta.iterdir() if presencia.is_file(p)]
    except OSError as error:
        log.warning("Could not list %r: %s", str(carpeta), error)
        return []
    del_usuario = _extensiones_del_usuario()
    audios = {p.stem: p for p in entradas if _es_audio(p, del_usuario)}
    letras = [p for p in entradas if p.suffix.lower() == ".lrc"]
    sin_su_letra = [
        (stem, ruta)
        for stem, ruta in audios.items()
        if lrc_on_disk(ruta) is False and lrc_on_disk(ruta, txt_path_for(ruta)) is False
    ]
    sin_letra = {normalize_text(stem): ruta for stem, ruta in sin_su_letra}
    cuantos: dict[str, int] = {}
    for stem, _ruta in sin_su_letra:
        cuantos[normalize_text(stem)] = cuantos.get(normalize_text(stem), 0) + 1
    salida: list[tuple[Path, Path | None, bool]] = []
    for letra in letras:
        if letra.stem in audios:
            continue
        clave = normalize_text(letra.stem)
        cuantas = cuantos.get(clave, 0)
        pareja = sin_letra.get(clave) if cuantas == 1 else None
        if cuantas > 1:
            log.warning(
                "%r matches %d audio files by name, so it was left alone",
                str(letra),
                cuantas,
            )
        salida.append((letra, pareja, cuantas > 1))
    return salida


def _carpetas_a_saltar() -> frozenset[str]:
    settings = get_app_settings()
    nombres = {item.lower() for item in settings.excluded_folders}
    nombres |= recycle_names()
    return frozenset(nombres)


async def sweep(session: AsyncSession, raices: list[str]) -> list[LooseLyric]:
    conocidas = {
        ruta.lower()
        for ruta in (await session.scalars(select(FileLyrics.lrc_path))).all()
        if ruta
    }
    conocidas |= {
        ruta.lower()
        for ruta in (await session.scalars(select(DiscardedFile.discarded_path))).all()
        if ruta
    }
    saltar = _carpetas_a_saltar()
    encontrados: list[LooseLyric] = []
    for raiz in raices:
        for directorio, subdirectorios, archivos in os.walk(raiz):
            if holds_marker(archivos):
                subdirectorios[:] = []
                continue
            subdirectorios[:] = [
                sub for sub in subdirectorios if sub.lower() not in saltar
            ]
            for letra, pareja, ambiguo in _sueltos_de(Path(directorio)):
                if str(letra).lower() in conocidas:
                    continue
                encontrados.append(LooseLyric(lrc=letra, audio=pareja, ambiguo=ambiguo))
    return encontrados
