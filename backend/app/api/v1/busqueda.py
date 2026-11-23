from typing import Annotated, Any
from fastapi import APIRouter, Query
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from app.api.deps import Session
from app.db.enums import FileStatus
from app.db.models import Album, Artist, File, Track
from app.services.filtro_texto import every_word_in, matches_first, search_words

router = APIRouter(tags=["search"])
_PER_GROUP = 8
_MIN_LENGTH = 2


@router.get("/search", summary="Search artists, albums, tracks and uncataloged files")
async def search(
    session: Session, q: Annotated[str, Query(max_length=200)] = ""
) -> dict[str, Any]:
    words = search_words(q)
    if len(" ".join(words)) < _MIN_LENGTH:
        return {"query": q, "too_short": True} | _empty()
    return {"query": q, "too_short": False} | {
        "artists": await _artists(session, words),
        "albums": await _albums(session, words),
        "tracks": await _tracks(session, words),
        "uncataloged": await _uncataloged(session, words),
    }


def _empty() -> dict[str, list[Any]]:
    return {"artists": [], "albums": [], "tracks": [], "uncataloged": []}


async def _artists(session: Session, words: list[str]) -> list[dict[str, Any]]:
    rows = await session.scalars(
        select(Artist)
        .where(Artist.in_catalog.is_(True), every_word_in(words, Artist.sort_name))
        .order_by(Artist.sort_name)
        .limit(_PER_GROUP)
    )
    return [{"id": row.id, "name": row.name} for row in rows]


async def _albums(session: Session, words: list[str]) -> list[dict[str, Any]]:
    rows = await session.scalars(
        select(Album)
        .options(selectinload(Album.artist))
        .join(Artist, Album.artist_id == Artist.id)
        .where(
            Album.in_catalog.is_(True),
            every_word_in(words, Album.title_norm, Artist.sort_name),
        )
        .order_by(matches_first(words, Album.title_norm), Album.title_norm)
        .limit(_PER_GROUP)
    )
    return [
        {
            "id": row.id,
            "title": row.title,
            "year": row.year,
            "artist_id": row.artist_id,
            "artist": row.artist.name if row.artist else None,
        }
        for row in rows
    ]


async def _tracks(session: Session, words: list[str]) -> list[dict[str, Any]]:
    rows = await session.scalars(
        select(Track)
        .options(selectinload(Track.album).selectinload(Album.artist))
        .join(Album, Track.album_id == Album.id)
        .join(Artist, Album.artist_id == Artist.id)
        .where(
            Track.in_catalog.is_(True),
            every_word_in(words, Track.title_norm, Artist.sort_name),
        )
        .order_by(matches_first(words, Track.title_norm), Track.title_norm)
        .limit(_PER_GROUP)
    )
    return [
        {
            "id": row.id,
            "title": row.title,
            "album_id": row.album_id,
            "album": row.album.title if row.album else None,
            "artist_id": row.album.artist_id if row.album else None,
            "artist": row.album.artist.name if row.album and row.album.artist else None,
        }
        for row in rows
    ]


async def _uncataloged(session: Session, words: list[str]) -> list[dict[str, Any]]:
    rows = await session.scalars(
        select(File)
        .where(
            File.track_id.is_(None),
            File.status == FileStatus.PRESENT,
            every_word_in(words, File.tag_search),
        )
        .order_by(File.tag_search)
        .limit(_PER_GROUP)
    )
    return [
        {
            "id": row.id,
            "path": row.path,
            "tag_artist": row.tag_artist,
            "tag_title": row.tag_title,
        }
        for row in rows
    ]
