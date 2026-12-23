from __future__ import annotations
import asyncio
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal
from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import Integer, case, cast, func, select
from sqlalchemy.orm import InstrumentedAttribute
from app.api.deps import (
    ArtistPagination,
    Pagination,
    Session,
    lyrics_pct,
    page_head,
    pct,
)
from app.clients.lrclib import entry_url, server_label
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings, save_app_settings
from app.db.base import RowId, in_values
from app.db.enums import (
    COVERED_LYRICS_STATUSES,
    ON_DISK,
    ActionType,
    CatalogStatus,
    DiscardReason,
    EntityType,
    FileStatus,
    LyricsSource,
    LyricsStatus,
    VersionDoubt,
    coverage_bucket,
    expects_lrc_file,
    needs_decision,
    unresolved_kind,
)
from app.db.models import (
    ActionLog,
    Album,
    Artist,
    File,
    FileLyrics,
    ForeignFile,
    Lyrics,
    Track,
)
from app.processes.p4_letras import next_retry_at, sin_duracion_fiable
from app.services import (
    comparar_lrc,
    descartes,
    dispersion,
    formatos,
    higiene,
    txt_ajeno,
)
from app.services.audio import (
    AudioReadError,
    QualityBadge,
    classify_badge,
    read_all_tags,
    usable_duration,
)
from app.services.duplicados import reported_groups
from app.services.filtro_texto import INITIAL_PATTERN, initial_is, initial_of
from app.services.letra_incrustada import is_lyrics_key
from app.services.lrc import (
    ISSUE_ARTIST_MISMATCH,
    ISSUE_DENSITY,
    ISSUE_EMPTY,
    ISSUE_ENCODING,
    ISSUE_EXCEEDS_DURATION,
    ISSUE_LINE_ENDINGS,
    ISSUE_TITLE_MISMATCH,
    ISSUE_UNORDERED,
    LrcFile,
    lrc_on_disk,
    lyric_file_for,
    lyric_fingerprint,
    noted_issues,
    read_lrc_bytes,
    read_lrc_detail,
    sort_verses,
    txt_path_for,
    validate_lrc,
)
from app.services.no_catalogados import uncataloged_reasons
from app.services.otros_nombres import missing_lyrics_hint
from app.services.problemas import (
    invalid_lrc_condition,
    length_unreadable_condition,
    unused_disk_lyric_condition,
)
from app.services.rutas import (
    PathValidationError,
    album_folder_of,
    downed_roots,
    is_medium_folder,
    is_own_root,
    path_key,
    root_of,
    validate_within_root,
)
from app.services.tareas import TaskBusy
from app.services.traza import attempts_of, describe

router = APIRouter(tags=["library"])
log = get_logger("Library")
_HEADER = re.compile("^\\[[^0-9][^\\]]*:")


def artist_order() -> Any:
    return func.lower(func.coalesce(Artist.sort_name, Artist.name))


_WITH_LYRICS = tuple(COVERED_LYRICS_STATUSES)


@dataclass
class _LyricCounts:
    files_total: int = 0
    synced: int = 0
    plain: int = 0
    instrumental: int = 0
    review: int = 0
    expected_on_disk: int = 0
    written: int = 0
    retrying: int = 0
    settled: int = 0
    unsearched: int = 0

    @property
    def with_lyrics(self) -> int:
        return self.synced + self.plain

    @property
    def coverage_pct(self) -> float:
        return lyrics_pct(self.synced, self.plain, self.instrumental, self.files_total)

    @property
    def could_have_lyrics(self) -> int:
        return self.expected_on_disk + self.retrying + self.settled + self.unsearched

    def add(
        self,
        state: LyricsStatus | None,
        on_disk: bool,
        total: int,
        doubt: VersionDoubt | None = None,
        offer: bool = False,
        provenance: bool = False,
    ) -> None:
        self.files_total += total
        bucket = coverage_bucket(state)
        if bucket != "none":
            setattr(self, bucket, getattr(self, bucket) + total)
        if expects_lrc_file(state):
            self.expected_on_disk += total
            if on_disk:
                self.written += total
        else:
            match unresolved_kind(state):
                case "retrying":
                    self.retrying += total
                case "settled":
                    self.settled += total
                case "unsearched":
                    self.unsearched += total
        if needs_decision(state, doubt, offer, provenance):
            self.review += total


def track_order() -> tuple[Any, ...]:
    numeric = Track.track_number.op("GLOB")("[0-9]*")
    return (
        case((numeric, 0), else_=1),
        case((numeric, cast(Track.track_number, Integer)), else_=0),
        Track.track_number,
    )


@router.get("/artists", summary="Artists with their coverage")
async def list_artists(
    session: Session,
    page: ArtistPagination,
    initial: Annotated[str | None, Query(pattern=INITIAL_PATTERN)] = None,
) -> dict[str, Any]:
    nombre = artist_order()
    condicion = (Artist.in_catalog.is_(True), initial_is(initial, nombre))
    total = await session.scalar(
        select(func.count()).select_from(Artist).where(*condicion)
    )
    rows = list(
        await session.scalars(
            select(Artist)
            .where(*condicion)
            .order_by(nombre)
            .limit(page.limit)
            .offset(page.offset)
        )
    )
    ids = [artist.id for artist in rows]
    lyrics = await _lyric_counts_by_artist(session, ids)
    catalog = await _catalog_counts_by_artist(session, ids)
    items = [
        _summary(
            artist,
            lyrics.get(artist.id, _LyricCounts()),
            catalog.get(artist.id, (0, 0, 0)),
        )
        for artist in rows
    ]
    letras = await session.scalars(
        select(initial_of(nombre)).where(Artist.in_catalog.is_(True)).distinct()
    )
    return {**_page(total, page, items), "initials": sorted(letras)}


def _lyrics_footnote(lyrics: _LyricCounts) -> str:
    faltan = lyrics.expected_on_disk - lyrics.written
    if faltan > 0:
        return f"{faltan} waiting to be written"
    if lyrics.files_total == 0:
        return "nothing downloaded"
    if lyrics.unsearched == lyrics.files_total:
        return "not searched yet"
    partes: list[str] = []
    if lyrics.instrumental:
        resto = lyrics.retrying + lyrics.settled + lyrics.unsearched
        partes.append(
            f"{lyrics.instrumental} instrumental"
            + (", none needed" if not resto else "")
        )
    if lyrics.unsearched:
        partes.append(f"{lyrics.unsearched} not searched")
    if lyrics.settled:
        partes.append(f"{lyrics.settled} with no lyric")
    if lyrics.retrying:
        partes.append(f"{lyrics.retrying} not found yet")
    return " · ".join(partes) if partes else "all written"


def _lyrics_detail(lyrics: _LyricCounts) -> str:
    partes = []
    if lyrics.synced:
        partes.append(f"{lyrics.synced} synced")
    if lyrics.plain:
        partes.append(f"{lyrics.plain} plain")
    if lyrics.instrumental:
        partes.append(f"{lyrics.instrumental} instrumental")
    if lyrics.retrying:
        partes.append(f"{lyrics.retrying} not found yet")
    if lyrics.settled:
        partes.append(f"{lyrics.settled} with no lyric")
    if lyrics.unsearched:
        partes.append(f"{lyrics.unsearched} not searched")
    partes.append(f"{lyrics.written} of {lyrics.could_have_lyrics} on disk")
    return " · ".join(partes)


async def _lyric_counts_by(
    session: Session, columna: InstrumentedAttribute[int], ids: list[int]
) -> dict[int, _LyricCounts]:
    if not ids:
        return {}
    consulta = (
        select(
            columna,
            Lyrics.status,
            FileLyrics.lrc_path.is_not(None),
            func.count(File.id),
            Lyrics.version_doubt,
            Lyrics.synced_offer.is_not(None),
            Lyrics.provenance_doubt.is_not(None),
        )
        .select_from(File)
        .join(Track, File.track_id == Track.id)
    )
    if columna is Album.artist_id:
        consulta = consulta.join(Album, Track.album_id == Album.id)
    rows = await session.execute(
        consulta.outerjoin(FileLyrics, FileLyrics.file_id == File.id)
        .outerjoin(Lyrics, FileLyrics.lyrics_id == Lyrics.id)
        .where(in_values(columna, ids), File.status == FileStatus.PRESENT)
        .group_by(
            columna,
            Lyrics.status,
            FileLyrics.lrc_path.is_not(None),
            Lyrics.version_doubt,
            Lyrics.synced_offer.is_not(None),
            Lyrics.provenance_doubt.is_not(None),
        )
    )
    counts: dict[int, _LyricCounts] = {}
    for clave, state, on_disk, total, doubt, offer, provenance in rows:
        tally = counts.setdefault(clave, _LyricCounts())
        tally.add(state, bool(on_disk), total, doubt, bool(offer), bool(provenance))
    return counts


async def _lyric_counts_by_artist(
    session: Session, artist_ids: list[int]
) -> dict[int, _LyricCounts]:
    return await _lyric_counts_by(session, Album.artist_id, artist_ids)


async def _catalog_counts_by_artist(
    session: Session, artist_ids: list[int]
) -> dict[int, tuple[int, int, int]]:
    if not artist_ids:
        return {}
    rows = await session.execute(
        select(
            Album.artist_id,
            func.count(Track.id),
            func.count(Track.id).filter(Track.has_file.is_(True)),
            func.count(func.distinct(Album.id)),
        )
        .select_from(Track)
        .join(Album, Track.album_id == Album.id)
        .where(in_values(Album.artist_id, artist_ids), Track.in_catalog.is_(True))
        .group_by(Album.artist_id)
    )
    return {
        artist_id: (total, with_file, albums)
        for artist_id, total, with_file, albums in rows
    }


def _summary(
    artist: Artist, lyrics: _LyricCounts, catalog: tuple[int, int, int]
) -> dict[str, Any]:
    catalog_total, catalog_with_file, albums_total = catalog
    return {
        "id": artist.id,
        "name": artist.name,
        "monitored": artist.monitored,
        "images": artist.images,
        "files_total": lyrics.files_total,
        "files_with_lyrics": lyrics.with_lyrics,
        "coverage_pct": lyrics.coverage_pct,
        "lyrics_expected_on_disk": lyrics.expected_on_disk,
        "lyrics_written": lyrics.written,
        "written_pct": pct(lyrics.written, lyrics.expected_on_disk),
        "lyrics_possible": lyrics.could_have_lyrics,
        "lyrics_note": _lyrics_footnote(lyrics),
        "lyrics_detail": _lyrics_detail(lyrics),
        "synced": lyrics.synced,
        "plain": lyrics.plain,
        "instrumental": lyrics.instrumental,
        "needs_review": lyrics.review,
        "albums_total": albums_total,
        "catalog_tracks_total": catalog_total,
        "catalog_tracks_with_file": catalog_with_file,
        "completeness_pct": pct(catalog_with_file, catalog_total),
    }


@router.get("/artists/{artist_id}", summary="One artist with its albums")
async def get_artist(artist_id: RowId, session: Session) -> dict[str, Any]:
    artist = await session.get(Artist, artist_id)
    if artist is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Artist not found")
    albums = list(
        await session.scalars(
            select(Album)
            .where(Album.artist_id == artist_id, Album.in_catalog.is_(True))
            .order_by(Album.year.is_(None), Album.year.desc(), Album.title)
        )
    )
    ids = [album.id for album in albums]
    lyrics = await _lyric_counts_by_album(session, ids)
    catalog = await _catalog_counts_by_album(session, ids)
    aviso = await missing_lyrics_hint(session, artist_id)
    return {
        **await _artist_summary(session, artist),
        "alias_hint": aviso.as_json() if aviso else None,
        "mbid": artist.mbid,
        "path": artist.path,
        "genres": artist.genres,
        "overview": artist.overview,
        "albums": [
            _album_fields(
                album,
                lyrics.get(album.id, _LyricCounts()),
                catalog.get(album.id, (0, 0)),
            )
            for album in albums
        ],
    }


async def _lyric_counts_by_album(
    session: Session, album_ids: list[int]
) -> dict[int, _LyricCounts]:
    return await _lyric_counts_by(session, Track.album_id, album_ids)


async def _catalog_counts_by_album(
    session: Session, album_ids: list[int]
) -> dict[int, tuple[int, int]]:
    if not album_ids:
        return {}
    rows = await session.execute(
        select(
            Track.album_id,
            func.count(Track.id),
            func.count(Track.id).filter(Track.has_file.is_(True)),
        )
        .where(in_values(Track.album_id, album_ids), Track.in_catalog.is_(True))
        .group_by(Track.album_id)
    )
    return {album_id: (total, with_file) for album_id, total, with_file in rows}


@router.get(
    "/albums/{album_id}/lrc-on-disk",
    summary="Whether each file's .lrc is really on disk",
)
async def album_lrc_on_disk(album_id: RowId, session: Session) -> dict[str, Any]:
    rows = list(
        await session.execute(
            select(File.id, File.path, FileLyrics.lrc_path)
            .join(Track, Track.id == File.track_id)
            .outerjoin(FileLyrics, FileLyrics.file_id == File.id)
            .where(Track.album_id == album_id, File.status == FileStatus.PRESENT)
        )
    )

    def mirar() -> list[dict[str, Any]]:
        caidas = downed_roots()

        def esta(path: str, escrita: str | None) -> bool | None:
            raiz = root_of(path)
            if raiz is None or raiz in caidas:
                return None
            return lrc_on_disk(path, escrita)

        return [
            {"file_id": file_id, "on_disk": esta(path, escrita)}
            for file_id, path, escrita in rows
        ]

    return {"items": await asyncio.to_thread(mirar)}


@router.get(
    "/albums/{album_id}/tracks", summary="Tracks of an album, with their lyric status"
)
async def list_album_tracks(album_id: RowId, session: Session) -> dict[str, Any]:
    album = await session.get(Album, album_id)
    if album is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
    rows = list(
        await session.execute(
            select(Track, File, Lyrics)
            .outerjoin(File, (File.track_id == Track.id) & File.status.in_(ON_DISK))
            .outerjoin(FileLyrics, FileLyrics.file_id == File.id)
            .outerjoin(Lyrics, FileLyrics.lyrics_id == Lyrics.id)
            .where(Track.album_id == album_id, Track.in_catalog.is_(True))
            .order_by(Track.medium_number, *track_order())
        )
    )
    artist = await session.get(Artist, album.artist_id)
    sample = next((item.path for _, item, _ in rows if item is not None), None)
    carpetas_por_disco: dict[int, list[str]] = {}
    for track, item, _ in rows:
        ruta = item.path if item is not None else track.lidarr_file_path
        if not ruta:
            continue
        carpetas_por_disco.setdefault(track.medium_number, []).append(
            str(Path(ruta).parent)
        )
    hogares = {
        disco: dispersion.main_folder(carpetas)
        for disco, carpetas in carpetas_por_disco.items()
    }
    tolerance_s = get_app_settings().catalog_duration_tolerance_s
    return {
        "album": {
            **await _album_summary(session, album),
            "path": album_folder_of(sample) if sample else None,
            "discs": len(album.media)
            if album.media
            else len({track.medium_number or 1 for track, _, _ in rows}) or 1,
        },
        "artist": {"id": artist.id, "name": artist.name} if artist else None,
        "tracks": [
            {
                "id": track.id,
                "title": track.title,
                "track_number": track.track_number,
                "medium_number": track.medium_number,
                "status": track.status,
                "duration_s": item.duration_s if item else None,
                "catalog_duration_ms": track.catalog_duration_ms,
                "duration_mismatch": _durations_differ(
                    item.duration_s if item else None,
                    track.catalog_duration_ms,
                    tolerance_s,
                ),
                "lyrics_status": lyric.status if lyric else None,
                "lyrics_source": lyric.source if lyric else None,
                "codec": item.codec if item else None,
                "bit_depth": item.bit_depth if item else None,
                "sample_rate": item.sample_rate if item else None,
                "bitrate": item.bitrate if item else None,
                "channels": item.channels if item else None,
                "extension": item.extension if item else None,
                "quality_class": classify_badge(
                    item.codec, item.bit_depth, item.sample_rate, item.bitrate
                )
                if item
                else None,
                "file_id": item.id if item else None,
                "has_lrc": bool(item and item.has_lrc),
                "lrc_valid": item.lrc_valid if item else None,
                "lrc_issues": item.lrc_issues if item else None,
                "lrc_noted": noted_issues(item.lrc_issues, synced=item.lrc_synced)
                if item
                else None,
                "lrc_accepted_invalid": comparar_lrc.accepted_but_invalid(item),
                "elsewhere": _fuera_de_sitio(track, item, hogares),
            }
            for track, item, lyric in rows
        ],
    }


def _fuera_de_sitio(
    track: Track, item: File | None, hogares: dict[int, str | None]
) -> str | None:
    hogar = hogares.get(track.medium_number)
    if hogar is None:
        return None
    ruta = item.path if item is not None else track.lidarr_file_path
    if not ruta:
        return None
    carpeta = str(Path(ruta).parent)
    return carpeta if path_key(carpeta) != path_key(hogar) else None


def _durations_differ(
    file_s: float | None, catalog_ms: int | None, tolerance_s: float
) -> bool:
    if not usable_duration(file_s):
        return False
    if not usable_duration(catalog_ms):
        return False
    return abs(file_s - catalog_ms / 1000) > tolerance_s


@router.get("/uncataloged", summary="Files on disk that Lidarr does not know")
async def list_uncataloged(session: Session, page: Pagination) -> dict[str, Any]:
    condition = (
        File.catalog_status == CatalogStatus.UNCATALOGED,
        File.status.in_(ON_DISK),
    )
    total = await session.scalar(
        select(func.count()).select_from(File).where(*condition)
    )
    rows = list(
        await session.scalars(
            select(File)
            .where(*condition)
            .order_by(File.path)
            .limit(page.limit)
            .offset(page.offset)
        )
    )
    reasons = await uncataloged_reasons(session, rows)
    return {
        **_page(total, page, []),
        "warning": "tag_data",
        "items": [
            {
                "id": item.id,
                "path": item.path,
                "reason": reasons[item.id],
                "audio_hash": item.audio_hash,
                "tag_artist": item.tag_artist,
                "tag_album": item.tag_album,
                "tag_title": item.tag_title,
                "duration_s": item.duration_s,
                "duration_suspect": item.duration_suspect,
                "extension": item.extension,
                "has_lrc": item.has_lrc,
            }
            for item in rows
        ],
    }


def _page(total: int | None, page: Pagination, items: list[Any]) -> dict[str, Any]:
    return {**page_head(total, page), "items": items}


async def _artist_summary(session: Session, artist: Artist) -> dict[str, Any]:
    return _summary(
        artist,
        (await _lyric_counts_by_artist(session, [artist.id])).get(
            artist.id, _LyricCounts()
        ),
        (await _catalog_counts_by_artist(session, [artist.id])).get(
            artist.id, (0, 0, 0)
        ),
    )


async def _album_summary(session: Session, album: Album) -> dict[str, Any]:
    return _album_fields(
        album,
        await _album_lyric_counts(session, album.id),
        await _album_catalog_counts(session, album.id),
    )


def _album_fields(
    album: Album, lyrics: _LyricCounts, catalog: tuple[int, int]
) -> dict[str, Any]:
    files_total = lyrics.files_total
    with_lyrics = lyrics.with_lyrics
    catalog_total, catalog_with_file = catalog
    return {
        "id": album.id,
        "title": album.title,
        "year": album.year,
        "album_type": album.album_type,
        "mbid": album.mbid,
        "release_mbid": album.release_mbid,
        "media": album.media,
        "monitored": album.monitored,
        "images": album.images,
        "files_total": files_total,
        "files_with_lyrics": with_lyrics,
        "coverage_pct": lyrics.coverage_pct,
        "lyrics_expected_on_disk": lyrics.expected_on_disk,
        "lyrics_written": lyrics.written,
        "written_pct": pct(lyrics.written, lyrics.expected_on_disk),
        "lyrics_possible": lyrics.could_have_lyrics,
        "lyrics_note": _lyrics_footnote(lyrics),
        "lyrics_detail": _lyrics_detail(lyrics),
        "synced": lyrics.synced,
        "plain": lyrics.plain,
        "instrumental": lyrics.instrumental,
        "catalog_tracks_total": catalog_total,
        "catalog_tracks_with_file": catalog_with_file,
        "completeness_pct": pct(catalog_with_file, catalog_total),
    }


async def _album_lyric_counts(session: Session, album_id: int) -> _LyricCounts:
    counts = await _lyric_counts_by_album(session, [album_id])
    return counts.get(album_id, _LyricCounts())


async def _album_catalog_counts(session: Session, album_id: int) -> tuple[int, int]:
    base = (
        select(func.count())
        .select_from(Track)
        .where(Track.album_id == album_id, Track.in_catalog.is_(True))
    )
    total = await session.scalar(base)
    with_file = await session.scalar(base.where(Track.has_file.is_(True)))
    return (total or 0, with_file or 0)


@router.get("/files/{file_id}/lrc", summary="The .lrc on disk next to a file")
async def read_file_lrc(file_id: RowId, session: Session) -> dict[str, Any]:
    item = await session.get(File, file_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    link = await session.scalar(select(FileLyrics).where(FileLyrics.file_id == item.id))
    target = lyric_file_for(item.path, link.lrc_path if link else None)
    try:
        validate_within_root(target)
    except PathValidationError:
        log.error("Refused to read a lyric outside the library: %s", target)
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lyric not found") from None
    content = await asyncio.to_thread(_read_text, target)
    if content is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "There is no lyric file next to this track."
        )
    stored = (
        await session.get(Lyrics, link.lyrics_id) if link and link.lyrics_id else None
    )
    known = stored.synced_content or stored.plain_content if stored else None
    return {
        "path": str(target),
        "content": content,
        "matches_database": None if known is None else _same_lyric(content, known),
        "valid": item.lrc_valid,
        "issues": item.lrc_issues,
        "source": stored.source if stored else None,
        "written_by": link.lrc_tool if link else None,
        "written_by_version": link.lrc_tool_version if link else None,
    }


def _same_lyric(on_disk: str, stored: str) -> bool:
    return _verses(on_disk) == _verses(sort_verses(stored))


def _verses(text: str) -> list[str]:
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip() and (not _HEADER.match(line.strip()))
    ]


def _read_text(target: Path) -> str | None:
    crudo = read_lrc_bytes(target, within_root=True)
    if crudo is None:
        return None
    try:
        texto = crudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = crudo.decode("latin-1")
    return texto.replace("\r\n", "\n").replace("\r", "\n")


@router.get(
    "/files/{file_id}/lrc-compare",
    summary="Compare a file's .lrc with its tags and with Lydarr's lyric",
)
async def compare_lrc(file_id: RowId, session: Session) -> dict[str, Any]:
    item = await session.get(File, file_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    try:
        return await comparar_lrc.comparison(session, item)
    except comparar_lrc.CompareError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error


class LrcDecision(BaseModel):
    decision: Literal["keep_file", "use_lydarr", "discard_and_search"]
    confirm_downgrade: bool = False


@router.post(
    "/files/{file_id}/lrc-decision",
    summary="Keep a file's .lrc, replace it with Lydarr's lyric, or discard it",
)
async def decide_lrc(
    file_id: RowId, body: LrcDecision, session: Session
) -> dict[str, Any]:
    item = await session.get(File, file_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    if item.status is not FileStatus.PRESENT:
        raise HTTPException(status.HTTP_409_CONFLICT, "This file is not on disk")
    try:
        if body.decision == "keep_file":
            hecho = await comparar_lrc.keep_file(
                session, item, confirm_downgrade=body.confirm_downgrade
            )
        else:
            hecho = await comparar_lrc.ACTIONS[body.decision](session, item)
    except comparar_lrc.DowngradeNotConfirmed as error:
        raise HTTPException(
            status.HTTP_409_CONFLICT, {"code": "downgrade", "message": str(error)}
        ) from error
    except comparar_lrc.CompareError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    except TaskBusy as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    await session.commit()
    return hecho


class ForeignTxtDecision(BaseModel):
    decision: Literal["replace", "keep", "use"]
    confirm: bool = False


@router.post(
    "/files/{file_id}/foreign-txt",
    summary="Replace the unknown .txt next to a file, or keep it",
)
async def decide_foreign_txt(
    file_id: RowId, body: ForeignTxtDecision, session: Session
) -> dict[str, Any]:
    item = await session.get(File, file_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    if item.status is not FileStatus.PRESENT:
        raise HTTPException(status.HTTP_409_CONFLICT, "This file is not on disk")
    try:
        if body.decision == "use":
            hecho = await txt_ajeno.use(session, item, confirmado=body.confirm)
        else:
            hecho = await txt_ajeno.ACTIONS[body.decision](session, item)
    except txt_ajeno.ForeignTxtError as error:
        detalle: Any = (
            {"code": error.code, "message": str(error)} if error.code else str(error)
        )
        raise HTTPException(status.HTTP_409_CONFLICT, detalle) from error
    await session.commit()
    return hecho


def _clase_de_lectura(motivo: str | None) -> str:
    texto = (motivo or "").lower()
    if "gave up after" in texto:
        return "timeout"
    if "tool not found" in texto:
        return "setup"
    return "file"


def _se_puede_apartar(row: File, lidarr_conoce: set[str]) -> bool:
    if row.status not in ON_DISK:
        return False
    if row.catalog_status is CatalogStatus.CATALOGED:
        return False
    return is_own_root(row.path) or row.path_lower not in lidarr_conoce


@router.get("/problems", summary="Files that need a human look")
async def list_problems(session: Session) -> dict[str, Any]:
    unreadable = list(
        await session.scalars(
            select(File).where(File.status == FileStatus.READ_ERROR).order_by(File.path)
        )
    )
    invalid = list(
        await session.scalars(
            select(File).where(invalid_lrc_condition()).order_by(File.path)
        )
    )
    sin_duracion = list(
        await session.scalars(
            select(File).where(length_unreadable_condition()).order_by(File.path)
        )
    )
    sin_usar = list(
        await session.scalars(
            select(File).where(unused_disk_lyric_condition()).order_by(File.path)
        )
    )
    nombrada: dict[int, str | None] = {}
    sincronizada: set[int] = set()
    for file_id, lrc_path, synced in await session.execute(
        select(FileLyrics.file_id, FileLyrics.lrc_path, Lyrics.synced_content)
        .outerjoin(Lyrics, Lyrics.id == FileLyrics.lyrics_id)
        .where(in_values(FileLyrics.file_id, [row.id for row in sin_usar]))
    ):
        nombrada[file_id] = lrc_path
        if synced:
            sincronizada.add(file_id)
    con_letra_de_lydarr: set[int] = set()
    instrumental: set[int] = set()
    for file_id, estado, con_contenido in await session.execute(
        select(
            FileLyrics.file_id,
            Lyrics.status,
            Lyrics.synced_content.is_not(None) | Lyrics.plain_content.is_not(None),
        )
        .join(Lyrics, Lyrics.id == FileLyrics.lyrics_id)
        .where(in_values(FileLyrics.file_id, [row.id for row in sin_usar]))
    ):
        if con_contenido:
            con_letra_de_lydarr.add(file_id)
        elif estado is LyricsStatus.INSTRUMENTAL:
            instrumental.add(file_id)
    lidarr_conoce = {
        ruta
        for (ruta,) in await session.execute(
            select(Track.lidarr_file_path_lower).where(
                Track.lidarr_file_path_lower.is_not(None)
            )
        )
    }
    lyric_of: dict[int, tuple[str | None, str | None]] = {}
    if invalid:
        for file_id, lrc_path, source in await session.execute(
            select(FileLyrics.file_id, FileLyrics.lrc_path, Lyrics.source)
            .outerjoin(Lyrics, FileLyrics.lyrics_id == Lyrics.id)
            .where(in_values(FileLyrics.file_id, [row.id for row in invalid]))
        ):
            lyric_of[file_id] = (lrc_path, source.value if source else None)
    shelves, fuera = await higiene.shelves(session)
    dispersos = await dispersion.scattered(session)
    groups = await reported_groups(session)
    releases = await _releases_of(
        session, [row.track_id for _hash, copies, _v in groups for row in copies]
    )
    duplicates = [
        {
            "audio_hash": audio_hash,
            "extra": verdict.extra,
            "finding": verdict.finding,
            "copies": [
                {
                    "id": row.id,
                    "path": row.path,
                    "extension": row.extension,
                    "duration_s": row.duration_s,
                    "size": row.size,
                    "bitrate": row.bitrate,
                    "has_lrc": row.has_lrc,
                    "spare": row.id in verdict.spare,
                    "place": dict(verdict.residence).get(row.id),
                    "cataloged": row.catalog_status is CatalogStatus.CATALOGED,
                    "can_set_aside": _se_puede_apartar(row, lidarr_conoce),
                    "release": releases.get(row.track_id),
                }
                for row in copies
            ],
        }
        for audio_hash, copies, verdict in groups
    ]
    return {
        "duplicates": duplicates,
        "unreadable": [
            {
                "id": row.id,
                "path": row.path,
                "reason": row.read_error,
                "kind": _clase_de_lectura(row.read_error),
                "can_set_aside": _se_puede_apartar(row, lidarr_conoce),
                "last_seen": row.updated_at,
            }
            for row in unreadable
        ],
        "unused_lyrics": [
            *(
                {
                    "id": row.id,
                    "kind": "foreign_txt",
                    "lyric_path": str(txt_path_for(row.path)),
                    "blocks_lyric": row.id not in sincronizada,
                    "has_lydarr_lyric": row.id in con_letra_de_lydarr,
                    "lydarr_says_instrumental": row.id in instrumental,
                    "issues": None,
                }
                for row in sin_usar
                if row.foreign_txt_fingerprint is not None
                and row.foreign_txt_kept != row.foreign_txt_fingerprint
            ),
            *(
                {
                    "id": row.id,
                    "kind": "not_captured",
                    "lyric_path": str(lyric_file_for(row.path, nombrada.get(row.id))),
                    "blocks_lyric": False,
                    "has_lydarr_lyric": row.id in con_letra_de_lydarr,
                    "lydarr_says_instrumental": row.id in instrumental,
                    "issues": row.capture_rejected,
                }
                for row in sin_usar
                if row.capture_rejected is not None
            ),
        ],
        "length_unreadable": [{"id": row.id, "path": row.path} for row in sin_duracion],
        "invalid_lrc": [
            {
                "id": row.id,
                "path": row.path,
                "lrc_path": lyric_of.get(row.id, (None, None))[0]
                or str(lyric_file_for(row.path)),
                "lrc_issues": row.lrc_issues,
                "source": lyric_of.get(row.id, (None, None))[1],
                "duration_s": row.duration_s,
            }
            for row in invalid
        ],
        "hygiene": shelves,
        "hygiene_kept_by_lidarr": fuera.by_lidarr,
        "hygiene_kept_by_name": fuera.by_name,
        "scattered": dispersos,
    }


async def _releases_of(
    session: Session, track_ids: list[int | None]
) -> dict[int, dict[str, Any]]:
    wanted = [track_id for track_id in track_ids if track_id is not None]
    if not wanted:
        return {}
    rows = await session.execute(
        select(Track.id, Track.title, Album.title, Artist.name)
        .join(Album, Track.album_id == Album.id)
        .join(Artist, Album.artist_id == Artist.id)
        .where(in_values(Track.id, wanted))
    )
    return {
        track_id: {"track": title, "album": album, "artist": artist}
        for track_id, title, album, artist in rows
    }


@router.get(
    "/tracks/{track_id}/inspect", summary="Everything Lydarr knows about a track"
)
async def inspect_track(track_id: RowId, session: Session) -> dict[str, Any]:
    track = await session.get(Track, track_id)
    if track is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Track not found")
    item = await session.scalar(
        select(File)
        .where(File.track_id == track.id)
        .order_by(
            case(
                (File.status == FileStatus.PRESENT, 0),
                (File.status == FileStatus.READ_ERROR, 1),
                else_=2,
            ),
            File.id,
        )
    )
    return await _inspection(session, item, track)


@router.get(
    "/files/{file_id}/inspect",
    summary="Everything Lydarr knows about an uncataloged file",
)
async def inspect_file(file_id: RowId, session: Session) -> dict[str, Any]:
    item = await session.get(File, file_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    track = await session.get(Track, item.track_id) if item.track_id else None
    detail = await _inspection(session, item, track)
    if item.catalog_status is not CatalogStatus.CATALOGED:
        reasons = await uncataloged_reasons(session, [item])
        detail["uncataloged"] = reasons.get(item.id)
    return detail


@router.get("/files/{file_id}/tags", summary="All tags of a file, read from disk")
async def file_tags(file_id: RowId, session: Session) -> dict[str, Any]:
    item = await session.get(File, file_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    try:
        validate_within_root(item.path)
    except PathValidationError as error:
        log.error("Rejected a tag read outside the library: %s", error)
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found") from error
    try:
        crudas = await asyncio.to_thread(read_all_tags, item.path)
    except AudioReadError as error:
        log.warning("Could not read the tags of %r: %s", item.path, error)
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"The tags could not be read: {error}"
        ) from error
    settings = get_app_settings()
    etiquetas: list[dict[str, Any]] = []
    for clave in sorted(crudas):
        if len(etiquetas) >= settings.tags_max_count:
            break
        valor = crudas[clave]
        if is_lyrics_key(clave):
            etiquetas.append({"key": clave, "lyrics": True, "chars": len(valor)})
            continue
        recortado = valor[: settings.tag_value_max_chars]
        etiquetas.append(
            {"key": clave, "value": recortado, "cut": len(recortado) < len(valor)}
        )
    return {
        "tags": etiquetas,
        "total": len(crudas),
        "truncated": len(crudas) > len(etiquetas),
    }


async def _inspection(
    session: Session, item: File | None, track: Track | None
) -> dict[str, Any]:
    album = (
        await session.get(Album, track.album_id) if track and track.album_id else None
    )
    artist = await session.get(Artist, album.artist_id) if album else None
    link = (
        await session.scalar(select(FileLyrics).where(FileLyrics.file_id == item.id))
        if item
        else None
    )
    lyric = (
        await session.get(Lyrics, link.lyrics_id) if link and link.lyrics_id else None
    )
    total = (
        await session.scalar(
            select(func.count())
            .select_from(Track)
            .where(Track.album_id == track.album_id)
        )
        if track and track.album_id
        else 0
    )
    settings = get_app_settings()
    detail = await _lyric_detail(item, link) if item else None
    return {
        "track": {
            "n": track.track_number if track else None,
            "title": _title_of(item, track),
            "duration": item.duration_s if item else None,
            "state": lyric.status if lyric else None,
        },
        "album": {
            "title": album.title if album else None,
            "artist": artist.name if artist else None,
            "trackCount": total or 0,
            "folder": album.path if album else None,
        },
        "file": _file_fields(item),
        "canSearch": comparar_lrc.can_search_again(item),
        "lyricsId": lyric.id if lyric else None,
        "canChoose": await comparar_lrc.lyric_can_be_chosen(session, lyric),
        "lidarr": {
            "catalogued": item.catalog_status == CatalogStatus.CATALOGED
            if item
            else None,
            "trackFileId": item.lidarr_trackfile_id if item else None,
            "imported": track.lidarr_date_added if track else None,
            "artistMbid": artist.mbid if artist else None,
            "recordingMbid": track.recording_mbid if track else None,
            "duration": (
                track.catalog_duration_ms / 1000
                if usable_duration(track.catalog_duration_ms)
                else None
            )
            if track
            else None,
            "monitored": track.in_catalog if track else None,
            "artistName": artist.name if artist else None,
        },
        "tags": _tag_fields(item),
        "lyric": _lyric_fields(
            item, link, lyric, detail, settings, await _dudas_zanjadas(session, lyric)
        ),
        "attempts": attempts_of(lyric.match_trace) if lyric else [],
        "nextRetry": next_retry_at(
            lyric, sin_duracion_fiable=await sin_duracion_fiable(session, lyric.id)
        )
        if lyric
        else None,
    }


def _title_of(item: File | None, track: Track | None) -> str | None:
    if track and track.title:
        return track.title
    return item.tag_title if item else None


def _path_parts(path: str) -> dict[str, str | None]:
    if is_own_root(path):
        return {
            "artistFolder": None,
            "albumFolder": None,
            "mediaFolder": None,
            "folder": os.path.dirname(path),
            "fileName": os.path.basename(path),
        }
    partes = path.rsplit("/", 3)
    if len(partes) < 3:
        return {
            "artistFolder": None,
            "albumFolder": None,
            "mediaFolder": None,
            "fileName": path.rsplit("/", 1)[-1],
        }
    nombre = partes[-1]
    hoja = partes[-2]
    es_disco = is_medium_folder(hoja)
    if es_disco and len(partes) == 4:
        return {
            "artistFolder": partes[0],
            "albumFolder": partes[1],
            "mediaFolder": hoja,
            "fileName": nombre,
        }
    return {
        "artistFolder": "/".join(partes[:-2]) if len(partes) > 2 else None,
        "albumFolder": hoja,
        "mediaFolder": None,
        "fileName": nombre,
    }


def _file_fields(item: File | None) -> dict[str, Any]:
    if item is None:
        return {}
    return {
        "id": item.id,
        "path": item.path,
        **_path_parts(item.path),
        "bytes": item.size,
        "format": item.codec or item.extension,
        **_quality_fields(item),
        "bitDepth": item.bit_depth,
        "sampleRate": item.sample_rate,
        "channels": item.channels,
        "bitrate": item.bitrate,
        "audioHash": item.audio_hash,
        "mtime": item.mtime,
    }


def _quality_fields(item: File) -> dict[str, Any]:
    clase = classify_badge(item.codec, item.bit_depth, item.sample_rate, item.bitrate)
    perfiles = {QualityBadge.HI_RES, QualityBadge.STUDIO, QualityBadge.CD}
    return {
        "profile": clase.value if clase in perfiles else None,
        "lowBitrate": clase is QualityBadge.LOSSY_LOW,
    }


def _tag_fields(item: File | None) -> dict[str, Any]:
    if item is None:
        return {}
    return {
        "artist": item.tag_artist,
        "albumArtist": item.tag_album_artist,
        "album": item.tag_album,
        "title": item.tag_title,
        "recordingMbid": item.tag_recording_mbid,
        "trackMbid": item.tag_track_mbid,
        "albumMbid": item.tag_album_mbid,
    }


async def _lyric_detail(item: File, link: FileLyrics | None) -> LrcFile | None:
    target = lyric_file_for(item.path, link.lrc_path if link else None)
    try:
        validate_within_root(target)
    except PathValidationError:
        log.error("Refused to inspect a lyric outside the library: %s", target)
        return None
    return await asyncio.to_thread(read_lrc_detail, target, within_root=True)


def _lrc_placement(item: File | None, link: Any) -> str | None:
    if item is None or link is None or (not link.lrc_path):
        return None
    audio, lrc = (item.path, link.lrc_path)
    if os.path.dirname(audio) != os.path.dirname(lrc):
        return "elsewhere"
    if (
        os.path.splitext(os.path.basename(audio))[0]
        != os.path.splitext(os.path.basename(lrc))[0]
    ):
        return "renamed"
    return "beside"


def _lrclib_entry(lyric: Lyrics | None) -> dict[str, Any]:
    if (
        lyric is None
        or lyric.source is not LyricsSource.LRCLIB
        or (not lyric.lrclib_id)
    ):
        return {}
    return {
        "lrclibId": lyric.lrclib_id,
        "lrclibUrl": entry_url(lyric.lrclib_id, lyric.lrclib_server),
        "lrclibServer": server_label(lyric.lrclib_server)
        if lyric.lrclib_server
        else None,
    }


async def _dudas_zanjadas(session: Session, lyric: Lyrics | None) -> set[str]:
    if lyric is None:
        return set()
    filas = list(
        await session.scalars(
            select(ActionLog.detail)
            .where(
                ActionLog.action == ActionType.REVIEW_RESOLVED,
                ActionLog.entity_type == EntityType.LYRICS,
                ActionLog.entity_id == lyric.id,
            )
            .order_by(ActionLog.id)
        )
    )
    huella = lyric_fingerprint(lyric.synced_content, lyric.plain_content)
    zanjadas: set[str] = set()
    for orden, detalle in enumerate(filas):
        if not (
            isinstance(detalle, dict)
            and detalle.get("decision") == "keep"
            and detalle.get("doubt")
        ):
            continue
        if "lyric_fingerprint" in detalle:
            vigente = detalle["lyric_fingerprint"] == huella
        else:
            vigente = all(
                (
                    isinstance(despues, dict) and despues.get("decision") == "keep"
                    for despues in filas[orden + 1 :]
                )
            )
        if vigente:
            zanjadas.add(str(detalle["doubt"]))
    return zanjadas


def _comprobaciones_de_version(
    lyric: Lyrics | None, zanjadas: set[str]
) -> list[dict[str, Any]]:
    duda = lyric.version_doubt if lyric else None
    return [
        {
            "id": tipo.value,
            "ok": duda is not tipo,
            "noted": duda is tipo,
            "pending": duda is tipo,
            "checkedByYou": duda is not tipo and tipo.value in zanjadas,
        }
        for tipo in (VersionDoubt.ENDS_EARLY, VersionDoubt.OTHER_VERSION)
    ]


def _lyric_fields(
    item: File | None,
    link: FileLyrics | None,
    lyric: Lyrics | None,
    detail: LrcFile | None,
    settings: Any,
    zanjadas: set[str] | None = None,
) -> dict[str, Any]:
    if detail is None:
        return {
            "present": False,
            "path": str(lyric_file_for(item.path, link.lrc_path if link else None))
            if item
            else None,
            "state": lyric.status if lyric else None,
            "attempts": lyric.attempts if lyric else 0,
            "lastAttempt": lyric.checked_at if lyric else None,
            **_lrclib_entry(lyric),
        }
    document = detail.document
    validation = validate_lrc(
        document,
        duration_s=item.duration_s if item else None,
        title=item.tag_title if item else None,
        artist=item.tag_artist if item else None,
        encoding_ok=detail.encoding_ok,
        line_endings_ok=detail.line_endings_ok,
    )
    failed = set(validation.issues)
    noted = set(validation.noted)
    tolerance = settings.lrc_duration_tolerance_s
    duration = item.duration_s if item else None
    return {
        "present": True,
        "path": str(lyric_file_for(item.path, link.lrc_path if link else None))
        if item
        else None,
        "bytes": detail.size_bytes,
        "encoding": detail.encoding,
        "lineEndings": detail.line_endings,
        "source": lyric.source if lyric else None,
        "matchedBy": describe(lyric.match_trace) if lyric else None,
        **_lrclib_entry(lyric),
        "placement": _lrc_placement(item, link),
        "acceptedInvalid": comparar_lrc.accepted_but_invalid(item),
        "state": lyric.status if lyric else None,
        "written": link.written_at if link else None,
        "writtenBy": link.lrc_tool if link else None,
        "writtenByVersion": link.lrc_tool_version if link else None,
        "headers": [[key, value] for key, value in document.tags.items()],
        "lines": [
            {
                "t": line.timestamp_s,
                "text": line.text or None,
                "beyond": bool(
                    duration
                    and line.timestamp_s is not None
                    and (line.timestamp_s > duration + tolerance)
                ),
            }
            for line in document.lines
        ],
        "validation": [
            {"id": check, "ok": check not in failed, "noted": check in noted}
            for check in (
                ISSUE_EMPTY,
                ISSUE_UNORDERED,
                ISSUE_EXCEEDS_DURATION,
                ISSUE_DENSITY,
                ISSUE_TITLE_MISMATCH,
                ISSUE_ARTIST_MISMATCH,
                ISSUE_ENCODING,
                ISSUE_LINE_ENDINGS,
            )
        ]
        + _comprobaciones_de_version(lyric, zanjadas or set()),
    }


SET_ASIDE_MAX = 10000


class ShelfRequest(BaseModel):
    files: list[RowId] = Field(min_length=1, max_length=SET_ASIDE_MAX)


class KeepRequest(BaseModel):
    id: RowId


@router.post(
    "/hygiene/keep", summary="Keep a file name next to music in Library hygiene"
)
async def keep_name(body: KeepRequest, session: Session) -> dict[str, Any]:
    fila = await session.get(ForeignFile, body.id)
    if fila is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "That file is no longer in Library hygiene. Scan the library and try again.",
        )
    nombre = Path(fila.path).name.lower()
    actuales = get_app_settings().hygiene_kept_names
    if nombre not in actuales:
        try:
            await save_app_settings(
                session, {"hygiene_kept_names": [*actuales, nombre]}
            )
        except ValueError as error:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from error
        await session.commit()
        log.info("Library hygiene: keeping files named %s next to music", nombre)
    return {"name": nombre, "kept": list(get_app_settings().hygiene_kept_names)}


async def _por_que_no_se_aparta(
    session: Session, fila: ForeignFile, no_se_apartan: set[str]
) -> str | None:
    if (fila.extension or "").lower() in no_se_apartan:
        return "is_audio"
    conocido = await session.scalar(
        select(File.id).where(File.path_lower == fila.path_lower)
    )
    if conocido is not None:
        return "is_a_file_lydarr_knows"
    es_una_letra = await session.scalar(
        select(FileLyrics.id).where(FileLyrics.lrc_path_lower == fila.path_lower)
    )
    return "is_a_lyric_lydarr_wrote" if es_una_letra is not None else None


@router.post(
    "/hygiene/set-aside", summary="Set aside what is not music from Lidarr's folders"
)
async def set_aside_shelf(body: ShelfRequest, session: Session) -> dict[str, Any]:
    filas = list(
        await session.scalars(
            select(ForeignFile)
            .where(in_values(ForeignFile.id, set(body.files)))
            .order_by(ForeignFile.path)
        )
    )
    if not filas:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Lydarr has nothing of its own to set aside there.",
        )
    carpetas = sorted({str(Path(fila.path).parent) for fila in filas})
    apartados: list[dict[str, Any]] = []
    rechazados: list[dict[str, Any]] = []
    fuera = await higiene.left_out(session, filas)
    for fila in [fila for fila in filas if fila.path_lower in fuera]:
        rechazados.append({"path": fila.path, "refused": "kept_next_to_music"})
    filas = [fila for fila in filas if fila.path_lower not in fuera]
    no_se_apartan = await formatos.extensions_to_keep(session)
    for fila in filas:
        motivo = await _por_que_no_se_aparta(session, fila, no_se_apartan)
        if motivo is not None:
            log.warning("Refusing to set aside %s: %s", fila.path, motivo)
            await session.delete(fila)
            await session.commit()
            rechazados.append({"path": fila.path, "refused": motivo})
            continue
        hecho = await descartes.set_aside_unknown(
            session,
            Path(fila.path),
            action=ActionType.FILE_RECYCLED,
            reason=DiscardReason.HYGIENE,
        )
        if "refused" in hecho:
            rechazados.append(hecho)
            continue
        await session.delete(fila)
        await session.commit()
        apartados.append(hecho)
    log.info(
        "Library hygiene: set aside %d file(s) from %d folder(s)",
        len(apartados),
        len(carpetas),
    )
    return {"folders": carpetas, "discarded": apartados, "refused": rechazados}
