from __future__ import annotations
from collections.abc import Iterator, Sequence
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
    session: AsyncSession, rows: list[File]
) -> dict[int, dict[str, Any]]:
    if not rows:
        return {}
    hashes = sorted({row.audio_hash for row in rows if row.audio_hash})
    twins: dict[str, str] = {}
    for tanda in _tandas(hashes):
        for path, audio_hash in await session.execute(
            select(File.path, File.audio_hash).where(
                File.audio_hash.in_(tanda),
                File.catalog_status == CatalogStatus.CATALOGED,
                File.status == FileStatus.PRESENT,
            )
        ):
            twins.setdefault(audio_hash, path)
    folders = sorted({path_key(album_folder_of(row.path)) for row in rows})
    albums: dict[str, Album] = {}
    for tanda in _tandas(folders):
        siblings = await session.execute(
            select(File.path_lower, Album)
            .join(Track, File.track_id == Track.id)
            .join(Album, Track.album_id == Album.id)
            .where(
                File.catalog_status == CatalogStatus.CATALOGED,
                File.status == FileStatus.PRESENT,
                or_(
                    *[
                        File.path_lower.startswith(f"{folder}/", autoescape=True)
                        for folder in tanda
                    ]
                ),
            )
        )
        for path_lower, album in siblings:
            albums.setdefault(path_key(album_folder_of(path_lower or "")), album)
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
    return {row.id: _reason_for(row, twins, albums, titles, presentes) for row in rows}


@dataclass(frozen=True, slots=True)
class _Pista:
    title: str
    ruta: str | None
    ruta_lower: str | None


def _reason_for(
    row: File,
    twins: dict[str, str],
    albums: dict[str, Album],
    titles: dict[int, list[_Pista]],
    presentes: set[str],
) -> dict[str, Any]:
    if not row.tag_artist:
        return {"code": "no_artist_tag"}
    twin = twins.get(row.audio_hash or "")
    if twin:
        return {"code": "same_audio_as_cataloged", "detail": twin}
    album = albums.get(path_key(album_folder_of(row.path)))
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
