from __future__ import annotations
import os
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.enums import CatalogStatus, FileStatus
from app.db.models import Album, File, Track
from app.services.normalizacion import title_matches
from app.services.rutas import album_folder_of, path_key

_POR_TANDA = 200
REASON_ORDER = (
    "no_artist_tag",
    "same_audio_as_cataloged",
    "folder_has_no_cataloged_files",
    "similar_title_in_album",
    "lidarr_file_missing",
    "lidarr_track_without_file",
    "not_in_catalog",
)


def reason_sort_key(reason: dict[str, Any] | None) -> int | None:
    code = (reason or {}).get("code")
    return REASON_ORDER.index(code) if code in REASON_ORDER else None


def _tandas(items: Sequence[Any], tamano: int = _POR_TANDA) -> Iterator[list[Any]]:
    for inicio in range(0, len(items), tamano):
        yield list(items[inicio : inicio + tamano])


async def uncataloged_reasons(
    session: AsyncSession, rows: Sequence[Any]
) -> dict[int, dict[str, Any]]:
    if not rows:
        return {}
    catalogados = (
        File.catalog_status == CatalogStatus.CATALOGED,
        File.status == FileStatus.PRESENT,
    )
    hashes = sorted({row.audio_hash for row in rows if row.audio_hash})
    twins: dict[str, str] = {}
    if len(hashes) > _POR_TANDA:
        for path, audio_hash in await session.execute(
            select(File.path, File.audio_hash)
            .where(*catalogados, File.audio_hash.is_not(None))
            .order_by(File.path_lower)
        ):
            twins.setdefault(audio_hash, path)
    else:
        for tanda in _tandas(hashes):
            for path, audio_hash in await session.execute(
                select(File.path, File.audio_hash)
                .where(File.audio_hash.in_(tanda), *catalogados)
                .order_by(File.path_lower)
            ):
                twins.setdefault(audio_hash, path)
    clave = _clave_de_album()
    carpeta_de = {row.id: clave(row.path) for row in rows}
    folders = sorted(set(carpeta_de.values()))
    albums: dict[str, Album] = {}
    con_album = (
        select(File.path_lower, Album)
        .join(Track, File.track_id == Track.id)
        .join(Album, Track.album_id == Album.id)
        .where(*catalogados)
        .order_by(File.path_lower)
    )
    if len(folders) > _POR_TANDA:
        for path_lower, album in await session.execute(con_album):
            albums.setdefault(clave(path_lower or ""), album)
    else:
        for tanda in _tandas(folders):
            siblings = await session.execute(
                con_album.where(
                    or_(
                        *[
                            File.path_lower.startswith(f"{folder}/", autoescape=True)
                            for folder in tanda
                        ]
                    )
                )
            )
            for path_lower, album in siblings:
                albums.setdefault(clave(path_lower or ""), album)
    titles: dict[int, list[_Pista]] = {}
    for tanda in _tandas(sorted({album.id for album in albums.values()})):
        for album_id, title, ruta, ruta_lower in await session.execute(
            select(
                Track.album_id,
                Track.title,
                Track.lidarr_file_path,
                Track.lidarr_file_path_lower,
            ).where(Track.album_id.in_(tanda), Track.in_catalog.is_(True))
        ):
            titles.setdefault(album_id, []).append(_Pista(title, ruta, ruta_lower))
    rutas = sorted(
        {
            pista.ruta_lower
            for lista in titles.values()
            for pista in lista
            if pista.ruta_lower
        }
    )
    presentes: set[str] = set()
    for tanda in _tandas(rutas):
        presentes.update(
            await session.scalars(
                select(File.path_lower).where(
                    File.path_lower.in_(tanda), File.status == FileStatus.PRESENT
                )
            )
        )
    return {
        row.id: _reason_for(
            row, albums.get(carpeta_de[row.id]), twins, titles, presentes
        )
        for row in rows
    }


def _clave_de_album() -> Callable[[str], str]:
    memo: dict[str, str] = {}

    def clave(ruta: str) -> str:
        carpeta = os.path.dirname(ruta)
        if carpeta not in memo:
            memo[carpeta] = path_key(album_folder_of(ruta))
        return memo[carpeta]

    return clave


@dataclass(frozen=True, slots=True)
class _Pista:
    title: str
    ruta: str | None
    ruta_lower: str | None


def _reason_for(
    row: Any,
    album: Album | None,
    twins: dict[str, str],
    titles: dict[int, list[_Pista]],
    presentes: set[str],
) -> dict[str, Any]:
    if not row.tag_artist:
        return {"code": "no_artist_tag"}
    twin = twins.get(row.audio_hash or "")
    if twin:
        return {"code": "same_audio_as_cataloged", "detail": twin}
    if album is None:
        return {"code": "folder_has_no_cataloged_files"}
    if row.tag_title:
        parecidas = [
            pista
            for pista in titles.get(album.id, [])
            if title_matches(pista.title, row.tag_title)
        ]
        con_archivo = next(
            (p for p in parecidas if p.ruta_lower and p.ruta_lower in presentes), None
        )
        if con_archivo:
            return {"code": "similar_title_in_album", "detail": con_archivo.title}
        perdida = next((p for p in parecidas if p.ruta), None)
        if perdida:
            return {"code": "lidarr_file_missing", "detail": perdida.ruta}
        if parecidas:
            return {"code": "lidarr_track_without_file", "detail": parecidas[0].title}
    return {"code": "not_in_catalog", "detail": album.title}
