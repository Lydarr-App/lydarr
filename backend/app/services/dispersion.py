from __future__ import annotations
import os
from collections import Counter
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.registro import get_logger
from app.db.models import Album, Artist, Track
from app.services import lidarr_config
from app.services.rutas import is_under, path_key

log = get_logger("Scatter")


def is_scattered(carpetas: set[str], *, carpeta_del_artista: str | None) -> bool:
    if not carpeta_del_artista:
        return False
    raiz = path_key(carpeta_del_artista)
    return any((not is_under(path_key(carpeta), raiz) for carpeta in carpetas))


def main_folder(carpetas: list[str]) -> str | None:
    if not carpetas:
        return None
    cuenta = Counter(carpetas)
    (primera, veces), *resto = cuenta.most_common()
    if resto and resto[0][1] == veces:
        return None
    return primera


def _orden_de_pista(item: dict[str, Any]) -> tuple[int, int, str]:
    crudo = (item.get("track") or "").strip()
    if crudo.isdigit():
        return (0, int(crudo), "")
    return (1, 0, crudo)


def _en_la_papelera(ruta: str, papelera: str | None) -> bool:
    if not papelera:
        return False
    return is_under(path_key(ruta), path_key(papelera), itself=False)


async def scattered(session: AsyncSession) -> list[dict[str, Any]]:
    filas = list(
        await session.execute(
            select(
                Track.album_id,
                Track.lidarr_file_path,
                Album.title,
                Artist.name,
                Artist.path,
                Track.title,
                Track.track_number,
            )
            .join(Album, Album.id == Track.album_id)
            .join(Artist, Artist.id == Album.artist_id)
            .where(Track.lidarr_file_path.is_not(None))
        )
    )
    papelera = await lidarr_config.recycle_bin(session)
    por_album: dict[int, dict[str, Any]] = {}
    for album_id, ruta, titulo, artista, carpeta_artista, pista, numero in filas:
        if _en_la_papelera(ruta, papelera):
            continue
        entrada = por_album.setdefault(
            album_id,
            {
                "album_id": album_id,
                "album": titulo,
                "artist": artista,
                "artist_folder": carpeta_artista,
                "misplaced": [],
                "total": 0,
            },
        )
        entrada["total"] += 1
        if is_scattered({os.path.dirname(ruta)}, carpeta_del_artista=carpeta_artista):
            entrada["misplaced"].append({"track": numero, "title": pista, "path": ruta})
    dispersos = []
    for entrada in por_album.values():
        if not entrada["misplaced"]:
            continue
        dispersos.append(
            {
                "album_id": entrada["album_id"],
                "album": entrada["album"],
                "artist": entrada["artist"],
                "artist_folder": entrada["artist_folder"],
                "misplaced": sorted(entrada["misplaced"], key=_orden_de_pista),
                "total": entrada["total"],
            }
        )
    dispersos.sort(key=lambda item: (item["artist"].lower(), item["album"].lower()))
    if dispersos:
        log.info(
            "%d album(s) have their files scattered across folders", len(dispersos)
        )
    return dispersos
