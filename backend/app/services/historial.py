from __future__ import annotations
from collections.abc import Sequence
from pathlib import PurePosixPath
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.registro import mask_detail
from app.db.base import in_values
from app.db.enums import ActionType, EntityType
from app.db.models import ActionLog, Album, Artist, File, Lyrics, Track

ROUTINE: frozenset[ActionType] = frozenset(
    {
        ActionType.SYNC_RUN,
        ActionType.SCAN_RUN,
        ActionType.RECONCILE_RUN,
        ActionType.LYRICS_LOOKUP_RUN,
        ActionType.MESSAGE_READ,
        ActionType.BACKUP_CREATED,
    }
)


async def record_action(
    session: AsyncSession,
    action: ActionType,
    *,
    entity_type: EntityType | None = None,
    entity_id: int | None = None,
    detail: dict[str, Any] | None = None,
) -> ActionLog:
    entry = ActionLog(
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        detail=mask_detail(detail),
    )
    session.add(entry)
    return entry


async def targets(session: AsyncSession, rows: Sequence[ActionLog]) -> dict[int, str]:
    ids: dict[EntityType, set[int]] = {}
    for row in rows:
        if row.entity_type is not None and row.entity_id is not None:
            ids.setdefault(row.entity_type, set()).add(row.entity_id)
    nombres: dict[tuple[EntityType, int], str] = {}
    if EntityType.FILE in ids:
        for fid, path, artista, titulo, tag_a, tag_t in await session.execute(
            select(
                File.id,
                File.path,
                Artist.name,
                Track.title,
                File.tag_artist,
                File.tag_title,
            )
            .outerjoin(Track, Track.id == File.track_id)
            .outerjoin(Album, Album.id == Track.album_id)
            .outerjoin(Artist, Artist.id == Album.artist_id)
            .where(in_values(File.id, ids[EntityType.FILE]))
        ):
            nombres[EntityType.FILE, fid] = (
                _par(artista, titulo) or _par(tag_a, tag_t) or PurePosixPath(path).name
            )
    if EntityType.ALBUM in ids:
        for aid, titulo, artista in await session.execute(
            select(Album.id, Album.title, Artist.name)
            .join(Artist, Artist.id == Album.artist_id)
            .where(in_values(Album.id, ids[EntityType.ALBUM]))
        ):
            nombres[EntityType.ALBUM, aid] = _par(artista, titulo) or titulo
    if EntityType.ARTIST in ids:
        for aid, nombre in await session.execute(
            select(Artist.id, Artist.name).where(
                in_values(Artist.id, ids[EntityType.ARTIST])
            )
        ):
            nombres[EntityType.ARTIST, aid] = nombre
    if EntityType.TRACK in ids:
        for tid, titulo, artista in await session.execute(
            select(Track.id, Track.title, Artist.name)
            .join(Album, Album.id == Track.album_id)
            .join(Artist, Artist.id == Album.artist_id)
            .where(in_values(Track.id, ids[EntityType.TRACK]))
        ):
            nombres[EntityType.TRACK, tid] = _par(artista, titulo) or titulo
    if EntityType.LYRICS in ids:
        for lid, artista, titulo in await session.execute(
            select(Lyrics.id, Lyrics.artist, Lyrics.title).where(
                in_values(Lyrics.id, ids[EntityType.LYRICS])
            )
        ):
            nombres[EntityType.LYRICS, lid] = _par(artista, titulo) or titulo
    return {
        row.id: nombres[row.entity_type, row.entity_id]
        for row in rows
        if row.entity_type is not None
        and row.entity_id is not None
        and ((row.entity_type, row.entity_id) in nombres)
    }


def _par(artista: str | None, titulo: str | None) -> str | None:
    return f"{artista} — {titulo}" if artista and titulo else None
