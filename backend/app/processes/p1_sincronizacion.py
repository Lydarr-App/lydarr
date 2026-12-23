from __future__ import annotations
import asyncio
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import NamedTuple
import httpx
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from app.clients.lidarr import (
    ArtistNotInLidarr,
    LidarrAlbum,
    LidarrArtist,
    LidarrAuthError,
    LidarrBusy,
    LidarrClient,
    LidarrError,
    LidarrImage,
    LidarrNotFound,
    LidarrServerError,
    LidarrTrack,
    LidarrTrackFile,
    LidarrUnavailable,
)
from app.clients.salida import outbound_options
from app.core.registro import get_logger, named
from app.core.settings_store import AppSettings, get_app_settings, is_configured
from app.db.base import in_values, utcnow
from app.db.enums import ActionType, EntityType, MessageLevel, RunStatus, TrackStatus
from app.db.models import Album, Artist, File, LidarrRootFolder, Track
from app.db.session import session_scope
from app.services import lidarr_config, revision_lidarr
from app.services.caratulas import cache_images
from app.services.historial import record_action
from app.services.mensajes import clear_message, raise_message
from app.services.normalizacion import normalize_text
from app.services.rutas import album_folder_of, path_key
from app.services.tareas import task_run

log = get_logger("Sync")
TASK_NAME = "sync_lidarr"
MESSAGE_UNAVAILABLE = "lidarr_unavailable"
MESSAGE_INCOMPLETE = "lidarr_sync_incomplete"
MESSAGE_INVALID_KEY = "lidarr_invalid_api_key"
MESSAGE_NOT_CONFIGURED = "lidarr_not_configured"
MESSAGE_CATALOG_SHRUNK = "lidarr_catalog_shrunk"
_MESSAGE_KEYS = (
    MESSAGE_UNAVAILABLE,
    MESSAGE_INCOMPLETE,
    MESSAGE_INVALID_KEY,
    MESSAGE_NOT_CONFIGURED,
)


@dataclass
class SyncResult:
    status: RunStatus
    artists_seen: int = 0
    artists_synced: int = 0
    albums: int = 0
    tracks: int = 0
    covers: int = 0
    uncataloged_artists: int = 0
    rematched_tracks: int = 0
    failed_artist: str | None = None
    conflicted_artists: list[str] = field(default_factory=list)
    message: str | None = None
    lost_files_held: int = 0
    lost_files_confirmed: int = 0

    @property
    def is_complete(self) -> bool:
        return self.status is RunStatus.COMPLETE


@dataclass
class _ArtistPayload:
    artist: LidarrArtist
    albums: list[LidarrAlbum] = field(default_factory=list)
    tracks: list[LidarrTrack] = field(default_factory=list)
    track_files: list[LidarrTrackFile] = field(default_factory=list)


async def sync_catalog(client: LidarrClient | None = None) -> SyncResult:
    owns_client = client is None
    lidarr = client or LidarrClient()
    try:
        async with task_run(TASK_NAME) as outcome:
            result = await _sync_catalog(lidarr)
            outcome.report(result.status, result.message)
        _pedir_reconciliacion(result)
        await _pedir_descatalogados(result)
        return result
    finally:
        if owns_client:
            await lidarr.aclose()


def _pedir_reconciliacion(result: SyncResult) -> None:
    if not result.is_complete or not result.rematched_tracks:
        return
    from app.core.planificador import get_scheduler
    from app.processes import p3_reconciliacion

    get_scheduler().pedir_turno(
        p3_reconciliacion.TASK_NAME,
        motivo=f"Lidarr moved {result.rematched_tracks} track file(s)",
    )


async def _pedir_descatalogados(result: SyncResult) -> None:
    if not result.is_complete:
        return
    async with session_scope() as session:
        pendientes = await session.scalar(
            select(func.count(File.id))
            .join(Track, Track.id == File.track_id)
            .where(Track.in_catalog.is_(False))
        )
    if not pendientes:
        return
    from app.core.planificador import get_scheduler
    from app.processes import p7_mantenimiento as p7

    get_scheduler().pedir_turno(
        p7.TASK_DECATALOGED, motivo=f"{pendientes} file(s) left Lidarr's catalogue"
    )


async def _sync_catalog(lidarr: LidarrClient) -> SyncResult:
    if not is_configured():
        log.warning(
            "Sync skipped: the Lidarr connection is missing. Configuring Lydarr is the first thing to do"
        )
        return await _finish(
            SyncResult(
                status=RunStatus.FAILED,
                message="Lydarr has no Lidarr connection configured yet.",
            ),
            message_key=MESSAGE_NOT_CONFIGURED,
            level=MessageLevel.WARNING,
        )
    try:
        artists = await lidarr.get_artists()
    except LidarrAuthError as error:
        log.error("Lidarr rejected the API key: %s", error)
        return await _finish(
            SyncResult(status=RunStatus.FAILED, message=str(error)),
            message_key=MESSAGE_INVALID_KEY,
            level=MessageLevel.ERROR,
        )
    except LidarrError as error:
        log.error("Lidarr did not respond: %s", error)
        return await _finish(
            SyncResult(status=RunStatus.FAILED, message=str(error)),
            message_key=MESSAGE_UNAVAILABLE,
            level=MessageLevel.ERROR,
        )
    result = SyncResult(status=RunStatus.COMPLETE, artists_seen=len(artists))
    log.info("Sync started, %d artists in the catalogue", len(artists))
    try:
        leido = await lidarr_config.refresh(lidarr)
    except Exception:
        log.exception("Reading the Lidarr configuration failed; the sync carries on")
    else:
        if leido.ok:
            try:
                async with session_scope() as session:
                    await revision_lidarr.report(session)
            except Exception:
                log.exception("The Lidarr setup review failed; the sync carries on")
        else:
            log.debug("The Lidarr configuration could not be read; review skipped")
    uncataloged = await _uncatalog_missing([artist.lidarr_id for artist in artists])
    result.uncataloged_artists = len(uncataloged)
    if uncataloged:
        log.info(
            "%d artists decatalogued, no longer in Lidarr: %s",
            len(uncataloged),
            named(uncataloged),
        )
    limite = _limite_de_espera()
    con_perdidas: dict[int, tuple[LidarrArtist, frozenset[int]]] = {}
    proxima_consulta = utcnow()
    for artist in artists:
        ocupado: list[str] = []
        if utcnow() >= proxima_consulta:
            ocupado = await _esperar_a_lidarr(lidarr, limite)
            proxima_consulta = utcnow() + timedelta(
                seconds=get_app_settings().task_retry_delay_s
            )
        if ocupado:
            log.warning(
                "Lidarr stayed busy with %s until the next sync; stopped at artist %d of %d (%s). Already synced artists are kept",
                ", ".join(ocupado),
                result.artists_synced + 1,
                len(artists),
                artist.name,
            )
            result.status = RunStatus.INCOMPLETE
            result.failed_artist = artist.name
            result.message = f"Lidarr stayed busy with {', '.join(ocupado)}; stopped at {artist.name}. The next sync completes the rest."
            break
        try:
            payload = await _fetch_artist(lidarr, artist)
        except LidarrAuthError as error:
            result.status = RunStatus.FAILED
            result.failed_artist = artist.name
            result.message = str(error)
            return await _finish(
                result, message_key=MESSAGE_INVALID_KEY, level=MessageLevel.ERROR
            )
        except LidarrError as error:
            log.error(
                "Interrupted at artist %d of %d (%s): %s. Already synced artists are kept; the one in progress is discarded whole, because its save is atomic",
                result.artists_synced + 1,
                len(artists),
                artist.name,
                error,
            )
            result.status = RunStatus.INCOMPLETE
            result.failed_artist = artist.name
            result.message = _interrupted(artist.name, error, result, len(artists))
            break
        try:
            counts = await _store_artist(payload)
        except IntegrityError:
            log.error(
                "Storing artist %s failed (Lidarr id %d, mbid %s). The artist is skipped and the pass continues; the rest of the catalogue is not affected",
                artist.name,
                artist.lidarr_id,
                artist.mbid,
            )
            result.status = RunStatus.INCOMPLETE
            result.conflicted_artists.append(artist.name)
            continue
        result.artists_synced += 1
        result.albums += counts.albums
        result.tracks += counts.tracks
        result.rematched_tracks += counts.rematched
        result.covers += await _cache_artwork(payload, lidarr.transport)
        if counts.held:
            result.lost_files_held += len(counts.held)
            con_perdidas[artist.lidarr_id] = (artist, counts.held)
    await _confirmar_perdidas(lidarr, con_perdidas, limite, result)
    log.info(
        "%d of %d artists synced, %d albums, %d tracks",
        result.artists_synced,
        result.artists_seen,
        result.albums,
        result.tracks,
    )
    if result.conflicted_artists:
        log.warning(
            "%d artists could not be stored and were skipped: %s",
            len(result.conflicted_artists),
            named(result.conflicted_artists),
        )
        clash = f"{len(result.conflicted_artists)} artists could not be stored: {named(result.conflicted_artists)}. Check the log for the details."
        result.message = (
            f"{result.message} {clash}"
            if result.message
            else f"{clash} The rest of the catalogue was synced."
        )
    return await _finish(
        result,
        message_key=MESSAGE_INCOMPLETE if not result.is_complete else None,
        level=MessageLevel.WARNING,
    )


def _interrupted(name: str, error: LidarrError, result: SyncResult, total: int) -> str:
    pendientes = total - result.artists_synced
    causa = (
        " Lidarr is up but fails on this artist, often because of its own database: check Lidarr's logs."
        if isinstance(error, LidarrServerError)
        else ""
    )
    return f"Interrupted at {name}: {error}.{causa} {pendientes} of {total} artists are not updated and are left out of reconciliation until a sync completes."


async def _ocupado(lidarr: LidarrClient) -> list[str]:
    try:
        return await lidarr.busy_with()
    except LidarrError as error:
        log.debug("Could not ask Lidarr what it is doing: %s", error)
        return []


async def _sin_esperar(lidarr: LidarrClient) -> None:
    ocupado = await _ocupado(lidarr)
    if ocupado:
        raise LidarrBusy(
            f"Lidarr is busy with {', '.join(ocupado)}. Try again when it finishes."
        )


def _limite_de_espera() -> datetime:
    return utcnow() + timedelta(seconds=get_app_settings().lidarr_sync_interval_s)


async def _esperar_a_lidarr(lidarr: LidarrClient, limite: datetime) -> list[str]:
    avisado = False
    while True:
        ocupado = await _ocupado(lidarr)
        if not ocupado:
            if avisado:
                log.info("Lidarr is free again; the sync carries on")
            return []
        espera = get_app_settings().task_retry_delay_s
        if utcnow() + timedelta(seconds=espera) >= limite:
            return ocupado
        if not avisado:
            log.info(
                "Lidarr is busy with %s; the sync waits, checking every %d s",
                ", ".join(ocupado),
                espera,
            )
            avisado = True
        await _dormir(espera)


async def _dormir(segundos: float) -> None:
    await asyncio.sleep(segundos)


async def _confirmar_perdidas(
    lidarr: LidarrClient,
    artistas: dict[int, tuple[LidarrArtist, frozenset[int]]],
    limite: datetime,
    result: SyncResult,
) -> None:
    if not artistas:
        return
    sin_releer: list[str] = []
    for artist, retenidas in artistas.values():
        if await _esperar_a_lidarr(lidarr, limite):
            sin_releer.append(artist.name)
            continue
        try:
            stored = await _store_artist(
                await _fetch_artist(lidarr, artist), confirmar=retenidas
            )
        except (LidarrError, IntegrityError) as error:
            log.warning("Second read of %s failed: %s", artist.name, error)
            sin_releer.append(artist.name)
            continue
        result.lost_files_confirmed += stored.confirmed
        result.rematched_tracks += stored.rematched
    log.info(
        "%d tracks came without the file they had in Lidarr; %d confirmed on a second read: %s",
        result.lost_files_held,
        result.lost_files_confirmed,
        named([artist.name for artist, _ in artistas.values()]),
    )
    if sin_releer:
        aviso = f"Lidarr could not be read a second time for {named(sin_releer)}; their tracks keep their files until the next sync checks them."
        log.warning(aviso)
        result.message = f"{result.message} {aviso}" if result.message else aviso


async def _resolve_artist(
    lidarr: LidarrClient, artist_lidarr_id: int, mbid: str | None
) -> LidarrArtist:
    try:
        candidato = await lidarr.get_artist(artist_lidarr_id)
    except LidarrNotFound:
        candidato = None
    else:
        if not mbid or candidato.mbid == mbid:
            return candidato
        log.warning(
            "Lidarr id %d now belongs to %s, not to the artist Lydarr expected; looking it up by its MusicBrainz id instead",
            artist_lidarr_id,
            candidato.name,
        )
    if not mbid:
        raise ArtistNotInLidarr(
            "Lidarr no longer has this artist under the id Lydarr knows, and it has no MusicBrainz id to find it by. Run a full sync."
        ) from None
    log.info(
        "Looking artist up by its MusicBrainz id %s; Lidarr id %d did not answer for it",
        mbid,
        artist_lidarr_id,
    )
    for otro in await lidarr.get_artists():
        if otro.mbid == mbid:
            log.info(
                "Artist %s found with Lidarr id %d instead of %d; the targeted pass continues",
                otro.name,
                otro.lidarr_id,
                artist_lidarr_id,
            )
            return otro
    raise ArtistNotInLidarr(
        "This artist is no longer in Lidarr. Its lyrics and files stay in Lydarr; run a full sync to update the catalogue."
    ) from None


async def sync_artist(
    artist_lidarr_id: int,
    client: LidarrClient | None = None,
    *,
    mbid: str | None = None,
) -> SyncResult:
    owns_client = client is None
    lidarr = client or LidarrClient()
    try:
        await _sin_esperar(lidarr)
        artist = await _resolve_artist(lidarr, artist_lidarr_id, mbid)
        payload = await _fetch_artist(lidarr, artist)
        stored = await _store_artist(payload)
        if stored.held and (not await _ocupado(lidarr)):
            payload = await _fetch_artist(lidarr, artist)
            stored = await _store_artist(payload, confirmar=stored.held)
    finally:
        if owns_client:
            await lidarr.aclose()
    albums, tracks = (stored.albums, stored.tracks)
    covers = await _cache_artwork(payload, transport=_transport_of(client))
    log.info(
        "Targeted sync of %s: %d albums, %d tracks, %d covers",
        artist.name,
        albums,
        tracks,
        covers,
    )
    return SyncResult(
        status=RunStatus.COMPLETE,
        artists_seen=1,
        artists_synced=1,
        albums=albums,
        tracks=tracks,
        covers=covers,
    )


async def _resolve_album(
    lidarr: LidarrClient, album_lidarr_id: int, artist: LidarrArtist, mbid: str | None
) -> LidarrAlbum:
    try:
        candidato = await lidarr.get_album(album_lidarr_id)
    except LidarrNotFound:
        candidato = None
    else:
        if candidato.artist_lidarr_id == artist.lidarr_id:
            if not mbid or candidato.mbid == mbid:
                return candidato
            log.warning(
                "Lidarr id %d now belongs to the album %s, not to the one Lydarr expected",
                album_lidarr_id,
                candidato.title,
            )
        elif candidato.artist_lidarr_id is None:
            for suyo in await lidarr.get_albums(artist.lidarr_id):
                if suyo.lidarr_id == candidato.lidarr_id:
                    if not mbid or candidato.mbid == mbid:
                        return candidato
                    break
            log.warning(
                "Lidarr did not say whose album %d is, and it is not among those of %s; it will not be taken as theirs",
                album_lidarr_id,
                artist.name,
            )
        else:
            log.warning(
                "Lidarr id %d now belongs to an album of artist %d, not to the one Lydarr expected",
                album_lidarr_id,
                candidato.artist_lidarr_id,
            )
    if not mbid:
        raise LidarrNotFound(
            "Lidarr no longer has this album under the id Lydarr knows, and it has no MusicBrainz id to find it by. Refresh the artist instead."
        ) from None
    for otro in await lidarr.get_albums(artist.lidarr_id):
        if otro.mbid == mbid:
            log.info(
                "Album %s found with Lidarr id %d instead of %d",
                otro.title,
                otro.lidarr_id,
                album_lidarr_id,
            )
            return otro
    raise LidarrNotFound(
        "This album is no longer in Lidarr. Refresh the artist to find out what changed."
    ) from None


async def sync_album(
    album_lidarr_id: int,
    artist_lidarr_id: int,
    client: LidarrClient | None = None,
    *,
    artist_mbid: str | None = None,
    album_mbid: str | None = None,
) -> SyncResult:
    owns_client = client is None
    lidarr = client or LidarrClient()
    try:
        await _sin_esperar(lidarr)
        artist = await _resolve_artist(lidarr, artist_lidarr_id, artist_mbid)
        album = await _resolve_album(lidarr, album_lidarr_id, artist, album_mbid)
        tracks = await lidarr.get_tracks(artist.lidarr_id, album.lidarr_id)
        track_files = await lidarr.get_track_files(artist.lidarr_id)
        guardado = await _store_album(album, tracks, track_files, artista=artist)
        if guardado is not None and guardado.held and (not await _ocupado(lidarr)):
            tracks = await lidarr.get_tracks(artist.lidarr_id, album.lidarr_id)
            track_files = await lidarr.get_track_files(artist.lidarr_id)
            guardado = await _store_album(
                album, tracks, track_files, artista=artist, confirmar=guardado.held
            )
    finally:
        if owns_client:
            await lidarr.aclose()
    if guardado is None:
        raise LidarrError("That album is not in Lydarr yet. Sync the artist first.")
    stored = guardado.count
    etiqueta = f"{artist.name} - {album.title}"
    covers = await _cache_covers(
        _as_images(album.images, etiqueta), _transport_of(client)
    )
    log.info(
        "Targeted sync of album %s: %d tracks, %d covers", album.title, stored, covers
    )
    return SyncResult(status=RunStatus.COMPLETE, albums=1, tracks=stored, covers=covers)


async def _artist_row(session: AsyncSession, artista: LidarrArtist) -> Artist | None:
    row = None
    if artista.mbid:
        row = await session.scalar(select(Artist).where(Artist.mbid == artista.mbid))
    else:
        row = await session.scalar(
            select(Artist).where(Artist.lidarr_id == artista.lidarr_id)
        )
    if row is not None and row.lidarr_id != artista.lidarr_id:
        ocupante = await session.scalar(
            select(Artist).where(
                Artist.lidarr_id == artista.lidarr_id, Artist.id != row.id
            )
        )
        if ocupante is not None:
            log.warning(
                "Lidarr id %d is being taken by %s; it belonged to %s, which keeps its row and loses its number until Lidarr reports it again",
                artista.lidarr_id,
                artista.name,
                ocupante.name,
            )
            ocupante.lidarr_id = None
            await session.flush()
        log.info(
            "Artist %s is renumbered in the catalogue: Lidarr id %d was %s",
            artista.name,
            artista.lidarr_id,
            row.lidarr_id,
        )
        row.lidarr_id = artista.lidarr_id
    return row


async def _store_album(
    album: LidarrAlbum,
    tracks: list[LidarrTrack],
    track_files: list[LidarrTrackFile],
    artista: LidarrArtist,
    *,
    confirmar: frozenset[int] = frozenset(),
) -> TrackUpsert | None:
    async with session_scope() as session:
        fila_artista = await _artist_row(session, artista)
        if fila_artista is None:
            return None
        row = await session.scalar(
            select(Album).where(
                Album.lidarr_id == album.lidarr_id, Album.artist_id == fila_artista.id
            )
        )
        if row is None and album.mbid:
            row = await session.scalar(
                select(Album).where(
                    Album.mbid == album.mbid, Album.artist_id == fila_artista.id
                )
            )
        if row is None:
            return None
        artist = await session.get(Artist, row.artist_id)
        if artist is None:
            return None
        await _free_album_number(session, album.lidarr_id, row.id)
        stored = await _upsert_albums(
            session, artist, [album], track_files, retire_missing=False
        )
        await session.flush()
        guardado = await _upsert_tracks(
            session, stored, tracks, track_files, confirmar=confirmar
        )
        row.last_synced_at = utcnow()
        return guardado


def _transport_of(client: LidarrClient | None) -> httpx.AsyncBaseTransport | None:
    return client.transport if client is not None else None


async def _cache_covers(
    images: list[dict[str, str]], transport: httpx.AsyncBaseTransport | None = None
) -> int:
    async with httpx.AsyncClient(**outbound_options(transport)) as client:
        return await cache_images(images, client)


async def _cache_artwork(
    payload: _ArtistPayload, transport: httpx.AsyncBaseTransport | None = None
) -> int:
    images = _as_images(payload.artist.images, payload.artist.name)
    for album in payload.albums:
        images += _as_images(album.images, f"{payload.artist.name} - {album.title}")
    return await _cache_covers(images, transport)


def _as_images(images: list[LidarrImage], label: str) -> list[dict[str, str | None]]:
    return [
        {
            "cover_type": image.cover_type,
            "url": image.url,
            "remote_url": image.remote_url,
            "label": label,
        }
        for image in images
    ]


async def _fetch_artist(lidarr: LidarrClient, artist: LidarrArtist) -> _ArtistPayload:
    return _ArtistPayload(
        artist=artist,
        albums=await lidarr.get_albums(artist.lidarr_id),
        tracks=await lidarr.get_tracks(artist.lidarr_id),
        track_files=await lidarr.get_track_files(artist.lidarr_id),
    )


class ArtistStored(NamedTuple):
    albums: int
    tracks: int
    rematched: int
    held: frozenset[int]
    confirmed: int


async def _store_artist(
    payload: _ArtistPayload, *, confirmar: frozenset[int] = frozenset()
) -> ArtistStored:
    async with session_scope() as session:
        artist_row = await _upsert_artist(session, payload.artist)
        await session.flush()
        albums_by_lidarr_id = await _upsert_albums(
            session, artist_row, payload.albums, payload.track_files
        )
        await session.flush()
        tracks = await _upsert_tracks(
            session,
            albums_by_lidarr_id,
            payload.tracks,
            payload.track_files,
            confirmar=confirmar,
        )
        artist_row.last_synced_at = utcnow()
    return ArtistStored(
        len(albums_by_lidarr_id),
        tracks.count,
        tracks.rematched,
        tracks.held,
        tracks.confirmed,
    )


def _release_lidarr_id(row: Artist | Album | Track, identity: str | None) -> None:
    if identity:
        row.lidarr_id = None


async def _root_folder_id(session: AsyncSession, source_path: str | None) -> int | None:
    if not source_path:
        return None
    clave = path_key(source_path)
    filas = await session.scalars(select(LidarrRootFolder))
    for fila in filas:
        if path_key(fila.source_path) == clave:
            return fila.id
    log.debug("Lidarr root %r is not in the stored root folders yet", source_path)
    return None


async def _upsert_artist(session: AsyncSession, artist: LidarrArtist) -> Artist:
    row = await session.scalar(
        select(Artist).where(Artist.lidarr_id == artist.lidarr_id)
    )
    if (
        row is not None
        and (not row.in_catalog or row.missing_since is not None)
        and (not (row.mbid and row.mbid == artist.mbid))
    ):
        log.info(
            "Lidarr reused id %d for %s; it belonged to %s, which Lidarr no longer reports and keeps its own row",
            artist.lidarr_id,
            artist.name,
            row.name,
        )
        row.lidarr_id = None
        await session.flush()
        row = None
    if row is None and artist.mbid:
        row = await session.scalar(select(Artist).where(Artist.mbid == artist.mbid))
        if row is not None:
            if row.lidarr_id is None:
                log.info(
                    "Artist %s is back in the catalogue with Lidarr id %d, matched by its MusicBrainz id: its albums, files and lyrics are kept",
                    artist.name,
                    artist.lidarr_id,
                )
            else:
                log.info(
                    "Artist %s came back with a new Lidarr id: %d was %d. Its MusicBrainz id is the same, so its albums, files and lyrics are kept",
                    artist.name,
                    artist.lidarr_id,
                    row.lidarr_id,
                )
            row.lidarr_id = artist.lidarr_id
    if row is None:
        row = Artist(lidarr_id=artist.lidarr_id)
        session.add(row)
    row.mbid = artist.mbid
    row.name = artist.name
    row.sort_name = normalize_text(artist.sort_name or artist.name)
    row.path = artist.path
    row.path_lower = path_key(artist.path) if artist.path else None
    row.root_folder_id = await _root_folder_id(session, artist.root_folder_source)
    row.monitored = artist.monitored
    row.overview = artist.overview
    row.genres = artist.genres or None
    row.images = [
        {"cover_type": image.cover_type, "url": image.url} for image in artist.images
    ] or None
    row.in_catalog = True
    row.missing_since = None
    return row


async def _upsert_albums(
    session: AsyncSession,
    artist: Artist,
    albums: list[LidarrAlbum],
    track_files: list[LidarrTrackFile],
    *,
    retire_missing: bool = True,
) -> dict[int, Album]:
    rows = list(
        await session.scalars(select(Album).where(Album.artist_id == artist.id))
    )
    existing = {row.lidarr_id: row for row in rows if row.lidarr_id is not None}
    by_mbid: dict[str, Album] = {}
    for row in rows:
        if not row.mbid:
            continue
        current = by_mbid.get(row.mbid)
        if current is None or (row.in_catalog, row.lidarr_id) > (
            current.in_catalog,
            current.lidarr_id,
        ):
            by_mbid[row.mbid] = row
    folders = _album_folders(track_files)
    stored: dict[int, Album] = {}
    for album in albums:
        row = existing.get(album.lidarr_id)
        if row is None and album.mbid:
            row = by_mbid.get(album.mbid)
            if row is not None:
                if row.lidarr_id is None:
                    log.info(
                        "Album %s of %s is back in the catalogue with Lidarr id %d, matched by its MusicBrainz id: its tracks and lyrics are kept",
                        album.title,
                        artist.name,
                        album.lidarr_id,
                    )
                else:
                    log.info(
                        "Album %s of %s came back with a new Lidarr id: %d was %d. Its MusicBrainz id is the same, so its tracks and lyrics are kept",
                        album.title,
                        artist.name,
                        album.lidarr_id,
                        row.lidarr_id,
                    )
                existing.pop(row.lidarr_id, None)
                by_mbid.pop(album.mbid, None)
                row.lidarr_id = album.lidarr_id
        if row is None:
            row = Album(lidarr_id=album.lidarr_id, artist_id=artist.id)
            session.add(row)
        row.mbid = album.mbid
        row.release_mbid = album.release_mbid
        row.title = album.title
        row.title_norm = normalize_text(album.title)
        row.release_date = album.release_date
        row.year = album.year
        row.album_type = album.album_type
        row.monitored = album.monitored
        row.overview = album.overview
        row.images = [
            {"cover_type": image.cover_type, "url": image.url} for image in album.images
        ] or None
        row.media = album.media or None
        folder = folders.get(album.lidarr_id)
        if folder is not None:
            row.path = folder
            row.path_lower = path_key(folder)
        row.in_catalog = True
        stored[album.lidarr_id] = row
    if retire_missing:
        kept = {id(row) for row in stored.values()}
        retired = [row for row in rows if id(row) not in kept]
        was_active = {id(row) for row in retired if row.in_catalog}
        for row in retired:
            row.in_catalog = False
            _release_lidarr_id(row, row.mbid)
        if retired:
            counts = await _retire_tracks_of(session, retired, artist.name)
            await _record_retirements(
                session, retired, artist, stored, counts, was_active
            )
    return stored


async def _record_retirements(
    session: AsyncSession,
    retired: list[Album],
    artist: Artist,
    stored: dict[int, Album],
    counts: dict[int, int],
    was_active: set[int],
) -> None:
    survivors = {row.mbid for row in stored.values() if row.mbid}
    for row in retired:
        if id(row) not in was_active and (not counts.get(row.id, 0)):
            continue
        await record_action(
            session,
            ActionType.SYNC_RUN,
            entity_type=EntityType.ALBUM,
            entity_id=row.id,
            detail={
                "event": "renumbered_by_lidarr"
                if row.mbid in survivors
                else "left_catalog",
                "artist": artist.name,
                "album": row.title,
                "tracks": counts.get(row.id, 0),
            },
        )


async def _retire_tracks_of(
    session: AsyncSession, albums: list[Album], artist_name: str
) -> dict[int, int]:
    ids = [album.id for album in albums]
    rows = list(
        await session.scalars(
            select(Track).where(
                in_values(Track.album_id, ids), Track.in_catalog.is_(True)
            )
        )
    )
    counts: dict[int, int] = dict.fromkeys(ids, 0)
    for row in rows:
        row.in_catalog = False
        _release_lidarr_id(row, row.track_mbid)
        counts[row.album_id] += 1
    if rows:
        log.info(
            "%d tracks of %s left the catalogue with their albums: %s",
            len(rows),
            artist_name,
            named([album.title for album in albums if counts[album.id]]),
        )
    return counts


async def _free_album_number(
    session: AsyncSession, lidarr_id: int, keep: int | None
) -> None:
    condiciones = [Album.lidarr_id == lidarr_id]
    if keep is not None:
        condiciones.append(Album.id != keep)
    ocupante = await session.scalar(select(Album).where(*condiciones))
    if ocupante is None:
        return
    log.warning(
        "Lidarr album id %d is being taken; it belonged to %s, which keeps its row and loses its number until Lidarr reports it again",
        lidarr_id,
        ocupante.title,
    )
    ocupante.lidarr_id = None
    await session.flush()


def _album_folders(track_files: list[LidarrTrackFile]) -> dict[int, str]:
    counts: dict[int, Counter[str]] = defaultdict(Counter)
    for item in track_files:
        if item.album_lidarr_id and item.path:
            counts[item.album_lidarr_id][album_folder_of(item.path)] += 1
    return {
        album_id: folders.most_common(1)[0][0] for album_id, folders in counts.items()
    }


class TrackUpsert(NamedTuple):
    count: int
    rematched: int
    held: frozenset[int] = frozenset()
    confirmed: int = 0


async def _upsert_tracks(
    session: AsyncSession,
    albums: dict[int, Album],
    tracks: list[LidarrTrack],
    track_files: list[LidarrTrackFile],
    *,
    confirmar: frozenset[int] = frozenset(),
) -> TrackUpsert:
    reemparejadas = 0
    retenidas: set[int] = set()
    confirmadas = 0
    if not albums:
        return TrackUpsert(0, 0)
    files_by_id = {item.lidarr_id: item for item in track_files}
    album_ids = [album.id for album in albums.values()]
    rows = list(
        await session.scalars(select(Track).where(in_values(Track.album_id, album_ids)))
    )
    existing = {row.lidarr_id: row for row in rows if row.lidarr_id is not None}
    by_mbid: dict[str, Track] = {}
    for row in rows:
        if not row.track_mbid:
            continue
        current = by_mbid.get(row.track_mbid)
        if current is None or (row.in_catalog, row.id) > (
            current.in_catalog,
            current.id,
        ):
            by_mbid[row.track_mbid] = row
    seen: set[int] = set()
    for track in tracks:
        album = albums.get(track.album_lidarr_id)
        if album is None:
            continue
        row = existing.get(track.lidarr_id)
        if row is None and track.mbid_track:
            row = by_mbid.get(track.mbid_track)
            if row is not None:
                existing.pop(row.lidarr_id, None)
                by_mbid.pop(track.mbid_track, None)
                row.lidarr_id = track.lidarr_id
        if row is None:
            row = Track(lidarr_id=track.lidarr_id, album_id=album.id)
            session.add(row)
        row.album_id = album.id
        row.recording_mbid = track.mbid_recording
        row.track_mbid = track.mbid_track
        row.title = track.title
        row.title_norm = normalize_text(track.title)
        row.track_number = track.track_number
        row.medium_number = track.medium_number
        row.catalog_duration_ms = track.catalog_duration_ms
        track_file = (
            files_by_id.get(track.track_file_id) if track.track_file_id else None
        )
        pierde = (
            row.in_catalog and row.lidarr_file_path is not None and (track_file is None)
        )
        if pierde and track.lidarr_id not in confirmar:
            retenidas.add(track.lidarr_id)
            seen.add(track.lidarr_id)
            continue
        if pierde:
            confirmadas += 1
        row.has_file = track.has_file
        row.lidarr_trackfile_id = track.track_file_id
        nueva_ruta = path_key(track_file.path) if track_file else None
        if row.id is not None and row.lidarr_file_path_lower != nueva_ruta:
            reemparejadas += 1
        row.lidarr_file_path = track_file.path if track_file else None
        row.lidarr_file_path_lower = nueva_ruta
        row.lidarr_date_added = track_file.date_added if track_file else None
        row.lidarr_cutoff_unmet = track_file.cutoff_not_met if track_file else None
        row.status = TrackStatus.WITH_FILE if track.has_file else TrackStatus.PENDING
        row.in_catalog = True
        seen.add(track.lidarr_id)
    for row in rows:
        if row.lidarr_id is not None and row.lidarr_id not in seen:
            row.in_catalog = False
            _release_lidarr_id(row, row.track_mbid)
    return TrackUpsert(len(seen), reemparejadas, frozenset(retenidas), confirmadas)


async def _uncatalog_missing(synced_lidarr_ids: list[int]) -> list[str]:
    settings = get_app_settings()
    async with session_scope() as session:
        rows = list(
            await session.scalars(select(Artist).where(Artist.in_catalog.is_(True)))
        )
        synced = set(synced_lidarr_ids)
        missing = [row for row in rows if row.lidarr_id not in synced]
        removed, waiting = _within_shrink_limit(missing, rows, settings)
        if waiting:
            await raise_message(
                session,
                MESSAGE_CATALOG_SHRUNK,
                level=MessageLevel.WARNING,
                detail={
                    "detail": f"Lidarr is reporting {len(missing)} of {len(rows)} artists as gone. {len(waiting)} are kept for now in case Lidarr is still importing, and are retired after {settings.catalog_shrink_grace_hours} hours without being reported.",
                    "artists": named([row.name for row in waiting]),
                },
            )
        else:
            await clear_message(session, MESSAGE_CATALOG_SHRUNK)
        for artist in removed:
            artist.in_catalog = False
            _release_lidarr_id(artist, artist.mbid)
            albums = list(
                await session.scalars(select(Album).where(Album.artist_id == artist.id))
            )
            for album in albums:
                album.in_catalog = False
                _release_lidarr_id(album, album.mbid)
            tracks = await _retire_tracks_of(session, albums, artist.name)
            await record_action(
                session,
                ActionType.SYNC_RUN,
                entity_type=EntityType.ARTIST,
                entity_id=artist.id,
                detail={
                    "event": "left_catalog",
                    "artist": artist.name,
                    "albums": len(albums),
                    "tracks": sum(tracks.values()),
                },
            )
    return [artist.name for artist in removed]


def _within_shrink_limit(
    missing: list[Artist], in_catalog: list[Artist], settings: AppSettings
) -> tuple[list[Artist], list[Artist]]:
    if len(missing) < 2:
        return (missing, [])
    proportion = len(missing) * 100 / len(in_catalog)
    if proportion <= settings.catalog_shrink_confirm_pct:
        return (missing, [])
    deadline = utcnow() - timedelta(hours=settings.catalog_shrink_grace_hours)
    aged = [
        row
        for row in missing
        if row.missing_since is not None and row.missing_since < deadline
    ]
    vencidos = {id(row) for row in aged}
    waiting = [row for row in missing if id(row) not in vencidos]
    now = utcnow()
    for row in waiting:
        if row.missing_since is None:
            row.missing_since = now
    if waiting:
        log.warning(
            "Lidarr reports %.0f%% less catalogue than Lydarr has: %d of %d artists are missing from its list. %d are kept for now, in case Lidarr is still importing; they are retired after %d hours without being reported. Waiting on: %s",
            proportion,
            len(missing),
            len(in_catalog),
            len(waiting),
            settings.catalog_shrink_grace_hours,
            named([row.name for row in waiting]),
        )
    return (aged, waiting)


async def _finish(
    result: SyncResult, *, message_key: str | None, level: MessageLevel
) -> SyncResult:
    async with session_scope() as session:
        await record_action(
            session,
            ActionType.SYNC_RUN,
            detail={
                "status": result.status.value,
                "artists_seen": result.artists_seen,
                "artists_synced": result.artists_synced,
                "albums": result.albums,
                "tracks": result.tracks,
                "uncataloged_artists": result.uncataloged_artists,
                "failed_artist": result.failed_artist,
            },
        )
        for key in _MESSAGE_KEYS:
            if key == message_key:
                await raise_message(
                    session,
                    key,
                    level=level,
                    detail={"detail": result.message, "artist": result.failed_artist},
                    red_after=timedelta(
                        hours=get_app_settings().sync_incomplete_red_after_h
                    )
                    if key == MESSAGE_INCOMPLETE
                    else None,
                )
            else:
                await clear_message(session, key)
    return result


__all__ = [
    "MESSAGE_CATALOG_SHRUNK",
    "MESSAGE_INCOMPLETE",
    "MESSAGE_NOT_CONFIGURED",
    "MESSAGE_INVALID_KEY",
    "MESSAGE_UNAVAILABLE",
    "TASK_NAME",
    "LidarrUnavailable",
    "SyncResult",
    "sync_catalog",
]
