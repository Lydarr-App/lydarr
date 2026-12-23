from __future__ import annotations
from typing import Annotated, Any
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy import select
from app.api.deps import WRONG_KEY, count_usage, note_rejection
from app.clients.lrclib import LrclibClient, LrclibError, LrclibLyrics, LrclibServers
from app.core.autenticacion import constant_time_equals
from app.core.settings_store import get_app_settings
from app.db.base import RowId
from app.db.enums import LyricsStatus
from app.db.models import Lyrics
from app.db.session import session_scope
from app.services.normalizacion import normalize_text, normalize_title, title_matches

router = APIRouter(tags=["lrclib"])
API = "lrclib"
_NOT_FOUND = "Not found."


def _forwards() -> bool:
    return get_app_settings().lrclib_api_forwards


DURATION_TOLERANCE_S = 2


async def _check_optional_key(
    request: Request,
    x_api_key: Annotated[str | None, Header(alias="X-Api-Key")] = None,
    api_key: Annotated[str | None, Query()] = None,
) -> None:
    settings = get_app_settings()
    if not settings.lrclib_api_requires_key:
        return
    provided = x_api_key or api_key
    if not provided or not constant_time_equals(provided, settings.api_key):
        await count_usage(API, WRONG_KEY, rejected=True)
        note_rejection("the LRCLIB-compatible API", request, what="API key")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key.",
        )


def _serialize(row: Lyrics) -> dict[str, Any]:
    instrumental = row.status in (
        LyricsStatus.INSTRUMENTAL,
        LyricsStatus.INSTRUMENTAL_CONFIRMED,
    )
    return {
        "id": row.lrclib_id or row.id,
        "trackName": row.title,
        "artistName": row.artist,
        "albumName": row.album,
        "duration": row.duration_s,
        "instrumental": instrumental,
        "plainLyrics": None if instrumental else row.plain_content,
        "syncedLyrics": None if instrumental else row.synced_content,
    }


def _from_remote(entry: LrclibLyrics) -> dict[str, Any]:
    return {
        "id": entry.id,
        "trackName": entry.track_name,
        "artistName": entry.artist_name,
        "albumName": entry.album_name,
        "duration": entry.duration_s,
        "instrumental": entry.instrumental,
        "plainLyrics": entry.plain_lyrics,
        "syncedLyrics": entry.synced_lyrics,
    }


@router.get("/get")
async def get_lyrics(
    artist_name: Annotated[str, Query()],
    track_name: Annotated[str, Query()],
    album_name: Annotated[str | None, Query()] = None,
    duration: Annotated[int | None, Query()] = None,
    _key: Annotated[None, Depends(_check_optional_key)] = None,
) -> dict[str, Any]:
    local = await _find_local(artist_name, track_name, duration)
    if local is not None:
        await count_usage(API, "/get", served_local=True)
        return _serialize(local)
    remote = await _ask_remote(artist_name, track_name, album_name, duration)
    if remote is not None:
        await count_usage(API, "/get", forwarded=True)
        return _from_remote(remote)
    await count_usage(API, "/get", forwarded=_forwards())
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND)


@router.get("/get/{lyrics_id}")
async def get_by_id(
    lyrics_id: RowId, _key: Annotated[None, Depends(_check_optional_key)] = None
) -> dict[str, Any]:
    async with session_scope() as session:
        row = await session.scalar(
            select(Lyrics).where(
                (Lyrics.lrclib_id == lyrics_id) | (Lyrics.id == lyrics_id)
            )
        )
        if row is not None:
            await count_usage(API, "/get/{id}", served_local=True)
            return _serialize(row)
    await count_usage(API, "/get/{id}")
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND)


_MAX_SEARCH_WORDS = 64


@router.get("/search")
async def search(
    q: Annotated[str | None, Query()] = None,
    track_name: Annotated[str | None, Query()] = None,
    artist_name: Annotated[str | None, Query()] = None,
    album_name: Annotated[str | None, Query()] = None,
    _key: Annotated[None, Depends(_check_optional_key)] = None,
) -> list[dict[str, Any]]:
    settings = get_app_settings()
    needle = (q or track_name or "").strip()
    async with session_scope() as session:
        query = select(Lyrics).where(
            Lyrics.synced_content.is_not(None) | Lyrics.plain_content.is_not(None)
        )
        if q and q.strip():
            palabras = list(dict.fromkeys(q.split()))
            if len(palabras) > _MAX_SEARCH_WORDS:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    f"Too many words in q: at most {_MAX_SEARCH_WORDS}.",
                )
            for palabra in palabras:
                norma = normalize_text(palabra)
                query = query.where(
                    Lyrics.title_norm.contains(norma, autoescape=True)
                    | Lyrics.artist_norm.contains(norma, autoescape=True)
                    | Lyrics.album.contains(palabra, autoescape=True)
                )
        elif needle:
            query = query.where(
                Lyrics.title_norm.contains(normalize_title(needle), autoescape=True)
            )
        if artist_name:
            query = query.where(
                Lyrics.artist_norm.contains(
                    normalize_text(artist_name), autoescape=True
                )
            )
        if album_name:
            query = query.where(Lyrics.album.contains(album_name, autoescape=True))
        rows = list(await session.scalars(query.limit(settings.page_size_max)))
    if rows:
        await count_usage(API, "/search", served_local=True)
        return [_serialize(row) for row in rows]
    if not settings.lrclib_api_forwards or not (artist_name or needle):
        await count_usage(API, "/search")
        return []
    try:
        async with LrclibServers(factory=LrclibClient) as servidores:
            remote = (
                await servidores.first(
                    lambda cliente: cliente.search(
                        query=q, track_name=track_name, artist_name=artist_name
                    )
                )
                or []
            )
    except LrclibError:
        await count_usage(API, "/search", error=True)
        return []
    await count_usage(API, "/search", forwarded=True)
    return [_from_remote(entry) for entry in remote]


async def _find_local(
    artist_name: str, track_name: str, duration: int | None
) -> Lyrics | None:
    artist_norm = normalize_text(artist_name)
    title_norm = normalize_title(track_name)
    async with session_scope() as session:
        candidates = list(
            await session.scalars(
                select(Lyrics).where(
                    Lyrics.artist_norm == artist_norm,
                    Lyrics.synced_content.is_not(None)
                    | Lyrics.plain_content.is_not(None),
                )
            )
        )
    for row in candidates:
        if row.title_norm != title_norm and (not title_matches(track_name, row.title)):
            continue
        if duration is not None and _too_far(row.duration_s, duration):
            continue
        return row
    return None


def _too_far(stored: int, asked: int) -> bool:
    return abs(stored - asked) > DURATION_TOLERANCE_S


async def _ask_remote(
    artist_name: str, track_name: str, album_name: str | None, duration: int | None
) -> LrclibLyrics | None:
    if not _forwards():
        return None
    try:
        async with LrclibServers(factory=LrclibClient) as servidores:
            return await servidores.first(
                lambda cliente: cliente.get(
                    artist_name, track_name, album_name=album_name, duration_s=duration
                )
            )
    except LrclibError:
        return None
