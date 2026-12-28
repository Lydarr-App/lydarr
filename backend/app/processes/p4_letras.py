from __future__ import annotations
import asyncio
import time
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.clients.lrclib import (
    LrclibClient,
    LrclibError,
    LrclibLyrics,
    LrclibRateLimited,
    LrclibServers,
    LrclibUnavailable,
    server_label,
)
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings
from app.db.base import in_values, utcnow
from app.db.enums import (
    HUMAN_SOURCES,
    ActionType,
    CatalogStatus,
    FileStatus,
    LyricsSource,
    LyricsStatus,
    MessageLevel,
    RunStatus,
    is_writable,
)
from app.db.models import Album, Artist, File, FileLyrics, Lyrics, Track
from app.db.session import session_scope
from app.processes import p2_escaneo as p2
from app.services import mundos
from app.services.alias_artista import aliases_for
from app.services.historial import record_action
from app.services.lrc import is_filler_lyric, parse_lrc, sort_verses, strip_lrc_header
from app.services.mensajes import clear_message, raise_message
from app.services.normalizacion import (
    artist_matches,
    normalize_text,
    normalize_title,
    strip_trailing_suffixes,
    title_matches,
)
from app.services.otra_version import length_differs, version_doubt
from app.services.tareas import report_progress, request_coverage_snapshot, task_run
from app.services.traza import (
    FAIL,
    MATCH,
    PENDING,
    SKIP,
    STAGE_ALIAS,
    STAGE_EXACT,
    STAGE_FILLER,
    STAGE_MEDLEY,
    STAGE_SEARCH,
    STAGE_SERVER,
    STAGE_STRIPPED,
    STAGE_TITLE_ONLY,
    Trace,
)

log = get_logger("Resolver")
TASK_NAME = "resolve_lyrics"
MESSAGE_LRCLIB_DOWN = "lrclib_unavailable"
_TERMINAL: frozenset[LyricsStatus] = frozenset(
    {
        LyricsStatus.SYNCED,
        LyricsStatus.INSTRUMENTAL,
        LyricsStatus.INSTRUMENTAL_CONFIRMED,
        LyricsStatus.NOT_A_COVER,
        LyricsStatus.MEDLEY,
        LyricsStatus.REVIEW,
    }
)
_SETTLED_BY_USER: frozenset[LyricsStatus] = frozenset(
    {LyricsStatus.INSTRUMENTAL_CONFIRMED, LyricsStatus.NOT_A_COVER}
)
_DONABLE: frozenset[LyricsStatus] = frozenset(
    {
        LyricsStatus.SYNCED,
        LyricsStatus.PLAIN,
        LyricsStatus.INSTRUMENTAL,
        LyricsStatus.INSTRUMENTAL_CONFIRMED,
    }
)
_QUALITY: dict[LyricsStatus, int] = {
    LyricsStatus.SYNCED: 3,
    LyricsStatus.PLAIN: 2,
    LyricsStatus.INSTRUMENTAL: 1,
}


@dataclass(frozen=True, slots=True)
class ForceOptions:
    replace_fetched: bool = True
    replace_manual: bool = False
    allow_downgrade: bool = False


@dataclass(frozen=True, slots=True)
class ResearchPreview:
    total: int = 0
    without_lyrics: int = 0
    with_fetched_lyrics: int = 0
    with_manual_lyrics: int = 0
    settled_by_you: int = 0
    with_synced_lyrics: int = 0


@dataclass
class ResolveResult:
    status: RunStatus
    files_considered: int = 0
    skipped_existing_lrc: int = 0
    skipped_manual: int = 0
    unresolvable: int = 0
    groups: int = 0
    artist_from_catalog: int = 0
    queries: int = 0
    reused: int = 0
    linked: int = 0
    synced: int = 0
    plain: int = 0
    instrumental: int = 0
    possible_instrumental: int = 0
    not_found: int = 0
    medley: int = 0
    review: int = 0
    upgraded: int = 0
    offered: int = 0
    unchanged: int = 0
    message: str | None = None
    by_server: dict[str, int] = field(default_factory=dict)

    @property
    def is_complete(self) -> bool:
        return self.status is RunStatus.COMPLETE


@dataclass(frozen=True, slots=True)
class LyricRequest:
    artist: str
    title: str
    album: str | None
    duration_s: float
    duration_suspect: bool
    artist_from_catalog: bool = False

    @property
    def identity(self) -> tuple[str, str, int]:
        return (
            normalize_text(self.artist),
            normalize_title(self.title),
            int(round(self.duration_s)),
        )


@dataclass
class _Group:
    request: LyricRequest
    file_ids: list[int] = field(default_factory=list)


async def preview_research(file_ids: Sequence[int]) -> ResearchPreview:
    counts = {"without": 0, "fetched": 0, "manual": 0, "settled": 0, "synced": 0}
    async with session_scope() as session:
        rows = await session.execute(
            select(File.path, File.catalog_status, Lyrics.status, Lyrics.source)
            .select_from(File)
            .outerjoin(FileLyrics, FileLyrics.file_id == File.id)
            .outerjoin(Lyrics, FileLyrics.lyrics_id == Lyrics.id)
            .where(in_values(File.id, file_ids), File.status == FileStatus.PRESENT)
        )
        total = 0
        for path, catalogo, status, source in rows:
            if not mundos.in_lookup_scope(path, catalogo, manual=True):
                continue
            total += 1
            if status in _SETTLED_BY_USER:
                counts["settled"] += 1
            elif source in HUMAN_SOURCES:
                counts["manual"] += 1
            elif source is not None:
                counts["fetched"] += 1
            else:
                counts["without"] += 1
            if status is LyricsStatus.SYNCED:
                counts["synced"] += 1
    return ResearchPreview(
        total=total,
        without_lyrics=counts["without"],
        with_fetched_lyrics=counts["fetched"],
        with_manual_lyrics=counts["manual"],
        settled_by_you=counts["settled"],
        with_synced_lyrics=counts["synced"],
    )


async def resolve_lyrics(
    *,
    file_ids: Sequence[int] | None = None,
    limit: int | None = None,
    force: ForceOptions | None = None,
    client: LrclibClient | LrclibServers | None = None,
) -> ResolveResult:
    owns_client = client is None
    lrclib = client or _servidores()
    try:
        async with task_run(TASK_NAME) as outcome:
            result = await _resolve(lrclib, file_ids=file_ids, limit=limit, force=force)
            outcome.report(
                result.status,
                result.message,
                groups=result.groups,
                queries=result.queries,
                reused=result.reused,
                by_server=result.by_server,
            )
        return result
    finally:
        if owns_client:
            await lrclib.aclose()


async def _resolve(
    lrclib: LrclibClient | LrclibServers,
    *,
    file_ids: Sequence[int] | None,
    limit: int | None,
    force: ForceOptions | None = None,
) -> ResolveResult:
    result = ResolveResult(status=RunStatus.COMPLETE)
    servidores = LrclibServers.of(lrclib)
    if not any((cliente.circuit.allow() for cliente in servidores.clients)):
        message = "LRCLIB not answering: " + ", ".join(
            (
                f"{numero} {cliente.label} ({cliente.circuit.last_failure or 'it failed recently'}; next try in {cliente.circuit.seconds_until_probe:.0f} s)"
                for numero, cliente in enumerate(servidores.clients, start=1)
            )
        )
        log.warning("Lyric resolution not started: %s", message)
        result.status = RunStatus.INCOMPLETE
        result.message = message
        return await _finish(result, message_key=MESSAGE_LRCLIB_DOWN)
    groups = await _collect_groups(result, file_ids=file_ids, limit=limit, force=force)
    result.groups = len(groups)
    log.info(
        "%d files considered in %d lyric groups%s",
        result.files_considered,
        result.groups,
        " (forced re-search)" if force is not None else "",
    )
    if result.artist_from_catalog:
        log.info(
            "%d of those groups take the artist from Lidarr's catalogue: the file has no artist tag. Expect a lower hit rate on compilations, where the catalogue reports the album artist",
            result.artist_from_catalog,
        )
    if result.skipped_existing_lrc:
        log.debug(
            "%d files skipped: .lrc already on disk, no query issued",
            result.skipped_existing_lrc,
        )
    cola: deque[tuple[_Group, int, float | None]] = deque(
        ((group, 0, None) for group in groups)
    )
    hechas = 0
    while cola:
        group, apartada, lista_en = cola.popleft()
        if lista_en is not None and (falta := (lista_en - time.monotonic())) > 0:
            if any((otra is None or otra <= time.monotonic() for _g, _n, otra in cola)):
                cola.append((group, apartada, lista_en))
                continue
            log.info(
                "Only songs waiting for a paused server are left; waiting %.0f s", falta
            )
            await _dormir(falta)
        hechas += 1
        report_progress(
            TASK_NAME,
            phase="Resolving lyrics",
            current=min(hechas, len(groups)),
            total=len(groups),
            detail=f"{group.request.artist} — {group.request.title}",
        )
        try:
            await _esperar_si_todos_en_pausa(servidores)
            await _resolve_group(servidores, group, result, force=force)
        except _Aplazada as aviso:
            if apartada >= get_app_settings().lrclib_retries:
                log.warning(
                    "Resolution interrupted, LRCLIB kept asking to slow down: %s", aviso
                )
                result.status = RunStatus.INCOMPLETE
                result.message = "LRCLIB kept asking Lydarr to slow down; the rest is left for the next run"
                break
            log.info(
                "Set aside until the end of the queue, %s: %s — %s",
                aviso,
                group.request.artist,
                group.request.title,
            )
            hechas -= 1
            cola.append((group, apartada + 1, time.monotonic() + aviso.wait_s))
        except LrclibUnavailable as error:
            log.warning("Resolution interrupted, LRCLIB unavailable: %s", error)
            result.status = RunStatus.INCOMPLETE
            result.message = str(error)
            break
        except LrclibError as error:
            log.error("Resolution interrupted: %s", error)
            result.status = RunStatus.INCOMPLETE
            result.message = str(error)
            break
    log.info(
        "%d queries, %d reused from the database: %d synced, %d plain, %d instrumental, %d not found, %d for review",
        result.queries,
        result.reused,
        result.synced,
        result.plain,
        result.instrumental,
        result.not_found,
        result.review,
    )
    if result.by_server:
        log.info(
            "Lyrics by server: %s",
            ", ".join((f"{n} from {nombre}" for nombre, n in result.by_server.items())),
        )
    return await _finish(
        result, message_key=None if result.is_complete else MESSAGE_LRCLIB_DOWN
    )


def _servidores() -> LrclibServers:
    return LrclibServers(factory=LrclibClient)


async def _esperar_si_todos_en_pausa(servidores: LrclibServers) -> None:
    pausas = [cliente.paused_for() for cliente in servidores.clients]
    if not pausas or not all((pausa > 0 for pausa in pausas)):
        return
    espera = min(pausas)
    tope = get_app_settings().lrclib_max_retry_after_s
    if espera > tope:
        raise LrclibUnavailable(
            servidores.none_answered(
                [
                    (
                        cliente,
                        LrclibRateLimited(
                            f"asked to wait {pausa:.0f} s, above the {tope:.0f} s cap"
                        ),
                    )
                    for cliente, pausa in zip(servidores.clients, pausas, strict=True)
                ]
            )
        )
    log.info("Every LRCLIB server asked to slow down; waiting %.0f s", espera)
    await _dormir(espera)


async def _dormir(segundos: float) -> None:
    await asyncio.sleep(segundos)


async def _collect_groups(
    result: ResolveResult,
    *,
    file_ids: Sequence[int] | None,
    limit: int | None,
    force: ForceOptions | None = None,
) -> list[_Group]:
    async with session_scope() as session:
        query = select(File).where(File.status == FileStatus.PRESENT)
        if file_ids is not None:
            query = query.where(in_values(File.id, file_ids))
        if force is not None and (not force.replace_manual):
            humanas = select(func.count()).select_from(
                query.where(File.id.in_(_humanas())).subquery()
            )
            result.skipped_manual = int(await session.scalar(humanas) or 0)
        query = query.where(File.id.not_in(_excluded(force)))
        files = list(await session.scalars(query))
        files = [
            item for item in files if in_lookup_scope(item, manual=force is not None)
        ]
        linked = set(
            await session.scalars(
                select(FileLyrics.file_id).where(
                    FileLyrics.file_id.in_(query.with_only_columns(File.id))
                )
            )
        )
        if force is None:
            sin_lrc = [
                item for item in files if item.id not in linked and (not item.has_lrc)
            ]
            if sin_lrc:
                vistos = await asyncio.to_thread(
                    lambda: sum((p2.notice_lrc_on_disk(item) for item in sin_lrc))
                )
                if vistos:
                    log.info(
                        "%d .lrc files appeared on disk since the last scan, and were checked before asking LRCLIB",
                        vistos,
                    )
        groups: dict[tuple[str, str, int], _Group] = {}
        for item in files:
            result.files_considered += 1
            if force is None and item.id not in linked and _has_usable_lrc(item):
                result.skipped_existing_lrc += 1
                continue
            request = await _build_request(session, item)
            if request is None:
                result.unresolvable += 1
                continue
            group = groups.get(request.identity)
            if group is None:
                group = _Group(request=request)
                groups[request.identity] = group
                if request.artist_from_catalog:
                    result.artist_from_catalog += 1
            elif group.request.duration_suspect and (not request.duration_suspect):
                group.request = request
            group.file_ids.append(item.id)
            if limit is not None and len(groups) >= limit:
                break
    return list(groups.values())


def in_lookup_scope(item: File, *, manual: bool = False) -> bool:
    return mundos.in_lookup_scope(item.path, item.catalog_status, manual=manual)


def _has_usable_lrc(item: File) -> bool:
    return bool(
        get_app_settings().skip_when_lrc_exists
        and item.has_lrc
        and item.lrc_valid
        and (not item.capture_rejected)
    )


async def count_never_looked_up(created_before: datetime) -> int:
    async with session_scope() as session:
        files = await session.scalars(
            select(File)
            .outerjoin(FileLyrics, FileLyrics.file_id == File.id)
            .where(
                File.status == FileStatus.PRESENT,
                FileLyrics.id.is_(None),
                File.created_at < created_before,
            )
        )
        return sum(
            (
                1
                for item in files
                if in_lookup_scope(item) and (not _has_usable_lrc(item))
            )
        )


def _humanas():
    return (
        select(FileLyrics.file_id)
        .join(Lyrics, FileLyrics.lyrics_id == Lyrics.id)
        .where(Lyrics.source.in_(HUMAN_SOURCES))
    )


def _excluded(force: ForceOptions | None):
    link = select(FileLyrics.file_id).join(Lyrics, FileLyrics.lyrics_id == Lyrics.id)
    if force is None:
        return link.where(
            Lyrics.status.in_(_TERMINAL)
            | Lyrics.source.in_(HUMAN_SOURCES) & (Lyrics.status != LyricsStatus.PLAIN)
        )
    conditions = [Lyrics.status.in_(_SETTLED_BY_USER)]
    if not force.replace_manual:
        conditions.append(Lyrics.source.in_(HUMAN_SOURCES))
    if not force.replace_fetched:
        conditions.append(Lyrics.source.is_not(None))
    combined = conditions[0]
    for extra in conditions[1:]:
        combined = combined | extra
    return link.where(combined)


async def lyric_by_identity(
    session: AsyncSession, identidad: tuple[str, str, int]
) -> Lyrics | None:
    artist_norm, title_norm, duracion = identidad
    return await session.scalar(
        select(Lyrics).where(
            Lyrics.artist_norm == artist_norm,
            Lyrics.title_norm == title_norm,
            Lyrics.duration_s == duracion,
        )
    )


async def lyric_identity_of(session: AsyncSession, item: File) -> LyricRequest | None:
    pedido = await _build_request(session, item)
    if pedido is not None:
        return pedido
    if not item.tag_artist or not item.duration_s or item.duration_s <= 0:
        return None
    return LyricRequest(
        artist=item.tag_artist.strip(),
        title=Path(item.path).stem,
        album=(item.tag_album or "").strip() or None,
        duration_s=item.duration_s,
        duration_suspect=item.duration_suspect,
    )


async def request_of_lyric(session: AsyncSession, row: Lyrics) -> LyricRequest:
    archivos = list(
        await session.scalars(
            select(File)
            .join(FileLyrics, FileLyrics.file_id == File.id)
            .where(FileLyrics.lyrics_id == row.id, File.status == FileStatus.PRESENT)
            .order_by(File.id)
        )
    )
    primero = archivos[0] if archivos else None
    return LyricRequest(
        artist=row.artist,
        title=row.title,
        album=row.album,
        duration_s=(primero.duration_s if primero else None) or row.duration_s,
        duration_suspect=any((archivo.duration_suspect for archivo in archivos)),
    )


async def _build_request(session: AsyncSession, item: File) -> LyricRequest | None:
    track: Track | None = None
    album: Album | None = None
    if item.track_id is not None:
        track = await session.get(Track, item.track_id)
        if track is not None:
            album = await session.get(Album, track.album_id)
    catalog_artist = None
    if album is not None:
        artist_row = await session.get(Artist, album.artist_id)
        catalog_artist = artist_row.name if artist_row is not None else None
    tag_artist = (item.tag_artist or "").strip()
    artist = tag_artist or (catalog_artist or "").strip()
    if not artist:
        return None
    title = (track.title if track else None) or (item.tag_title or "")
    title = title.strip()
    if not title:
        return None
    if not item.duration_s or item.duration_s <= 0:
        return None
    album_name = (album.title if album else None) or item.tag_album
    return LyricRequest(
        artist=artist,
        title=title,
        album=(album_name or "").strip() or None,
        duration_s=item.duration_s,
        duration_suspect=item.duration_suspect,
        artist_from_catalog=not tag_artist,
    )


async def _resolve_group(
    lrclib: LrclibClient | LrclibServers,
    group: _Group,
    result: ResolveResult,
    *,
    force: ForceOptions | None = None,
) -> None:
    existing = await _load_existing(group.request.identity)
    rechazados = rejected_ids(existing.rejected_lrclib_ids if existing else None)
    async with session_scope() as session:
        alias = await aliases_for(session, group.request.artist)
    if (
        force is None
        and existing is not None
        and (
            not _should_retry(
                existing, sin_duracion_fiable=group.request.duration_suspect
            )
        )
    ):
        log.debug(
            'Lyric reused from the database for "%s - %s" (%s), no query issued',
            group.request.artist,
            group.request.title,
            existing.status.value,
        )
        await _link(group, existing.id, result)
        result.reused += 1
        return
    inherited = await _inherited_lyrics(group.file_ids) if force is None else None
    if inherited is not None and (
        not artist_matches(group.request.artist, inherited.artist)
    ):
        log.info(
            'Not inheriting the lyric of the same track: it is filed under "%s" and this file is tagged "%s"',
            inherited.artist,
            group.request.artist,
        )
        inherited = None
    if (
        inherited is not None
        and existing is not None
        and (_quality(inherited.status) < _quality(existing.status))
    ):
        inherited = None
    if inherited is not None:
        gap = reuse_gap(inherited, group.request.duration_s)
        manual = inherited.source in HUMAN_SOURCES
        if _should_retry(inherited) and (not manual):
            outcome = await _cascada(lrclib, group.request, result, rechazados, alias)
            if outcome.entry is not None and _quality(outcome.status) > _quality(
                inherited.status
            ):
                lyrics_id, improved = await _store(
                    group.request, outcome, result, force=force
                )
                await _link(
                    group,
                    lyrics_id,
                    result,
                    mark_for_write=improved or force is not None,
                )
                return
            await _link(group, inherited.id, result, duration_gap_s=gap)
            result.reused += 1
            return
        if gap is None or manual:
            log.debug(
                'Lyric inherited from another file of the same track for "%s - %s" (%s), no query issued',
                group.request.artist,
                group.request.title,
                inherited.status.value,
            )
            await _link(group, inherited.id, result, duration_gap_s=gap)
            result.reused += 1
            return
        outcome = await _cascada(lrclib, group.request, result, rechazados, alias)
        if outcome.entry is not None and _quality(outcome.status) >= _quality(
            inherited.status
        ):
            lyrics_id, improved = await _store(
                group.request, outcome, result, force=force
            )
            await _link(
                group, lyrics_id, result, mark_for_write=improved or force is not None
            )
            return
        log.info(
            'LRCLIB has nothing for "%s - %s" (%.0f s); keeping the lyric of the same track, which is %.1f s off. Flagged for review',
            group.request.artist,
            group.request.title,
            group.request.duration_s,
            gap,
        )
        await _link(group, inherited.id, result, duration_gap_s=gap)
        result.reused += 1
        return
    outcome = await _cascada(lrclib, group.request, result, rechazados, alias)
    log.debug(
        'Cascade for "%s - %s" (%.0f s): %s',
        group.request.artist,
        group.request.title,
        group.request.duration_s,
        outcome.status.value,
    )
    if force is not None and (not force.allow_downgrade):
        enlazada = await _linked_lyrics(group.file_ids)
        if enlazada is not None and _quality(outcome.status) < _quality(
            enlazada.status
        ):
            log.info(
                'Search again for "%s - %s" found nothing as good as the lyric it already has; keeping it',
                group.request.artist,
                group.request.title,
            )
            result.unchanged += 1
            return
    lyrics_id, improved = await _store(group.request, outcome, result, force=force)
    await _link(group, lyrics_id, result, mark_for_write=improved or force is not None)


@dataclass(frozen=True, slots=True)
class _Outcome:
    status: LyricsStatus
    entry: LrclibLyrics | None = None
    source: LyricsSource | None = None
    trace: Trace = field(default_factory=Trace)
    server: str | None = None


_COMPLETAS = frozenset({LyricsStatus.SYNCED, LyricsStatus.INSTRUMENTAL})
_RANGO = {
    LyricsStatus.SYNCED: 3,
    LyricsStatus.INSTRUMENTAL: 3,
    LyricsStatus.PLAIN: 2,
    LyricsStatus.POSSIBLE_INSTRUMENTAL: 1,
}


class _Aplazada(Exception):
    def __init__(self, wait_s: float) -> None:
        super().__init__(f"waiting {wait_s:.0f} s for a server that asked to slow down")
        self.wait_s = wait_s


class _TrazaDe:
    def __init__(self, trace: Trace, servidor: str | None) -> None:
        self._trace = trace
        self._prefijo = f"{servidor} · " if servidor else ""

    def add(self, stage: str, verdict: str, detail: str) -> None:
        self._trace.add(stage, verdict, self._prefijo + detail)


async def _etapas_en(
    lrclib: LrclibClient,
    request: LyricRequest,
    result: ResolveResult,
    rechazados: frozenset[int],
    trace: _TrazaDe,
) -> _Outcome | None:
    stages = set(get_app_settings().lyrics_enabled_stages)
    if request.artist_from_catalog:
        log.debug(
            'Artist "%s" comes from Lidarr, not from the file tag', request.artist
        )
    tolerance_s = get_app_settings().lyrics_reuse_tolerance_s
    fallback: tuple[str, LrclibLyrics] | None = None
    cantada_vista = False
    if 1 not in stages:
        trace.add(STAGE_EXACT, SKIP, "disabled in settings")
    elif request.duration_suspect:
        trace.add(
            STAGE_EXACT,
            SKIP,
            "the duration of this file is unreliable, and it is what makes this stage exact",
        )
    else:
        result.queries += 1
        entry = await lrclib.get(
            request.artist,
            request.title,
            album_name=request.album,
            duration_s=request.duration_s,
        )
        if entry is not None and entry.id in rechazados:
            trace.add(STAGE_EXACT, FAIL, "the entry it found is one you rejected")
        elif entry is not None and _runs_past_the_end(
            entry.synced_lyrics, request, tolerance_s
        ):
            trace.add(
                STAGE_EXACT,
                FAIL,
                f"all four fields agreed, but its synced lyric runs past the end of this file's {request.duration_s:.0f} s — another version",
            )
            reserva = _without_synced([entry])
            if reserva is not None:
                fallback = (STAGE_EXACT, reserva)
            cantada_vista = True
        elif entry is not None:
            log.debug("Stage 1: exact match, no fallback needed")
            trace.add(
                STAGE_EXACT,
                MATCH,
                f"all four fields agreed — artist, title, album and {request.duration_s:.0f} s",
            )
            return _classify(entry, trace)
        else:
            trace.add(STAGE_EXACT, FAIL, "no entry with those four fields")
    for stage, name, title in (
        (2, STAGE_SEARCH, request.title),
        (3, STAGE_STRIPPED, strip_trailing_suffixes(request.title)),
    ):
        if stage not in stages:
            trace.add(name, SKIP, "disabled in settings")
            continue
        if stage == 3 and title == request.title:
            trace.add(
                name,
                SKIP,
                "the title has no suffix to strip, so this would repeat stage 2",
            )
            continue
        result.queries += 1
        candidates = _sin_rechazados(
            await lrclib.search(artist_name=request.artist, track_name=title),
            rechazados,
        )
        valid = _valid(candidates, request, title)
        entry = _synced_that_fits(valid, request, tolerance_s)
        if entry is not None:
            log.debug("Stage %d: %d candidates, one valid", stage, len(candidates))
            trace.add(
                name,
                MATCH,
                f"{len(candidates)} candidates, one passed artist and title validation — {entry.artist_name} — {entry.track_name}",
            )
            return _classify(entry, trace)
        if valid:
            log.debug(
                "Stage %d: %d valid, no synced lyric within %.1f s of %.0f s",
                stage,
                len(valid),
                tolerance_s,
                request.duration_s,
            )
            trace.add(name, FAIL, _no_synced_fits(valid, request, tolerance_s))
            if fallback is None:
                reserve = _without_synced(valid, sung_elsewhere=cantada_vista)
                if reserve is not None:
                    fallback = (name, reserve)
            cantada_vista = cantada_vista or any(
                (_words(candidate.synced_lyrics) for candidate in valid)
            )
            continue
        if candidates:
            log.debug(
                "Stage %d: %d candidates, none passed artist and title validation",
                stage,
                len(candidates),
            )
            trace.add(
                name,
                FAIL,
                f"{len(candidates)} candidates, none passed artist and title validation",
            )
        else:
            trace.add(name, FAIL, "no candidates")
    if fallback is not None:
        name, entry = fallback
        trace.add(name, MATCH, _fallback_detail(entry))
        return _classify(entry, trace)
    return None


NOTHING_FOUND = frozenset(
    {LyricsStatus.NOT_FOUND, LyricsStatus.REVIEW, LyricsStatus.MEDLEY}
)


async def _cascada(
    lrclib: LrclibClient | LrclibServers,
    request: LyricRequest,
    result: ResolveResult,
    rechazados: frozenset[int],
    alias: Sequence[str],
) -> _Outcome:
    outcome = await _run_cascade(lrclib, request, result, rechazados)
    if outcome.status not in NOTHING_FOUND:
        return outcome
    for otro in alias:
        intento = await _run_cascade(
            lrclib, replace(request, artist=otro), result, rechazados, por_artista=True
        )
        for paso in intento.trace.attempts:
            outcome.trace.add(f"as {otro} · {paso.stage}", paso.verdict, paso.detail)
        if intento.status not in NOTHING_FOUND:
            outcome.trace.add(
                STAGE_ALIAS, MATCH, f"found as {otro}, an alias of {request.artist}"
            )
            log.info(
                'Lyric for "%s - %s" found as %s, an alias of the artist',
                request.artist,
                request.title,
                otro,
            )
            return replace(intento, trace=outcome.trace)
        outcome.trace.add(STAGE_ALIAS, FAIL, f"nothing as {otro} either")
    return outcome


async def _run_cascade(
    lrclib: LrclibClient | LrclibServers,
    request: LyricRequest,
    result: ResolveResult,
    rechazados: frozenset[int] = frozenset(),
    *,
    por_artista: bool = False,
) -> _Outcome:
    servidores = LrclibServers.of(lrclib)
    trace = Trace()
    varios = len(servidores.clients) > 1
    mejor: _Outcome | None = None
    respondieron: list[LrclibClient] = []
    caidos: list[tuple[LrclibClient, LrclibError]] = []
    pausa: float | None = None
    for cliente in servidores.clients:
        try:
            outcome = await _etapas_en(
                cliente,
                request,
                result,
                rechazados,
                _TrazaDe(trace, cliente.label if varios else None),
            )
        except LrclibRateLimited as error:
            if error.wait_s is None:
                if len(servidores.clients) == 1:
                    raise
                trace.add(
                    STAGE_SERVER,
                    SKIP,
                    f"{cliente.label} asked to wait longer than Lydarr waits",
                )
                caidos.append((cliente, error))
                continue
            trace.add(STAGE_SERVER, SKIP, f"{cliente.label} asked to slow down")
            pausa = max(pausa or 0.0, error.wait_s)
            continue
        except LrclibUnavailable as error:
            trace.add(STAGE_SERVER, SKIP, f"{cliente.label} is not answering")
            caidos.append((cliente, error))
            continue
        respondieron.append(cliente)
        if outcome is None:
            continue
        outcome = replace(outcome, server=cliente.public_url)
        if outcome.status in _COMPLETAS:
            return replace(outcome, trace=trace)
        if mejor is None or _RANGO[outcome.status] > _RANGO[mejor.status]:
            mejor = outcome
    if pausa is not None:
        raise _Aplazada(pausa)
    if not respondieron:
        raise LrclibUnavailable(servidores.none_answered(caidos))
    if mejor is not None:
        return replace(mejor, trace=trace)
    if por_artista:
        return _Outcome(status=LyricsStatus.NOT_FOUND, trace=trace)
    stages = set(get_app_settings().lyrics_enabled_stages)
    primero = respondieron[0]
    if 4 not in stages:
        trace.add(STAGE_TITLE_ONLY, SKIP, "disabled in settings")
    else:
        result.queries += 1
        candidates = await primero.search(track_name=request.title)
        if candidates:
            log.debug("Stage 4: title only, sent to review (87%% measured error rate)")
            trace.add(
                STAGE_TITLE_ONLY,
                PENDING,
                f"{len(candidates)} candidates by title alone — queued for review and never written, because searching by title alone has a measured 87% error rate",
            )
            return _Outcome(
                status=LyricsStatus.REVIEW,
                entry=candidates[0],
                trace=trace,
                server=primero.public_url,
            )
        trace.add(STAGE_TITLE_ONLY, FAIL, "no candidates")
    if _looks_like_medley(request.title):
        trace.add(
            STAGE_MEDLEY,
            PENDING,
            "the title looks like a medley, and no source has one as a single piece",
        )
        return _Outcome(status=LyricsStatus.MEDLEY, trace=trace)
    return _Outcome(status=LyricsStatus.NOT_FOUND, trace=trace)


def _valid(
    candidates: Sequence[LrclibLyrics], request: LyricRequest, title: str
) -> list[LrclibLyrics]:
    return [
        candidate
        for candidate in candidates
        if artist_matches(request.artist, candidate.artist_name)
        and title_matches(title, candidate.track_name)
    ]


def _words(text: str | None) -> bool:
    return bool(text) and (not is_filler_lyric(text))


def _synced_that_fits(
    valid: Sequence[LrclibLyrics], request: LyricRequest, tolerance_s: float
) -> LrclibLyrics | None:
    if request.duration_suspect:
        return None
    for candidate in valid:
        if candidate.duration_s is None or not _words(candidate.synced_lyrics):
            continue
        if length_differs(candidate.duration_s, request.duration_s):
            continue
        if _runs_past_the_end(candidate.synced_lyrics, request, tolerance_s):
            continue
        return candidate
    return None


def _runs_past_the_end(
    synced: str | None, request: LyricRequest, tolerance_s: float
) -> bool:
    ultima = parse_lrc(synced or "").last_sung_s
    return ultima is not None and ultima > request.duration_s + tolerance_s


@dataclass(frozen=True, slots=True)
class Candidate:
    entry: LrclibLyrics
    problem: str | None
    fits: bool
    server: str | None = None

    @property
    def valid(self) -> bool:
        return self.problem is None


async def fresh_candidates(
    lrclib: LrclibClient | LrclibServers,
    request: LyricRequest,
    alias: Sequence[str] = (),
) -> list[Candidate]:
    titulos = tuple(
        dict.fromkeys((request.title, strip_trailing_suffixes(request.title)))
    )
    artistas = tuple(dict.fromkeys((request.artist, *alias)))

    async def de(cliente: LrclibClient) -> list[tuple[LrclibLyrics, str]]:
        encontrados: list[tuple[LrclibLyrics, str]] = []
        for artista in artistas:
            for title in titulos:
                for candidate in await cliente.search(
                    artist_name=artista, track_name=title
                ):
                    encontrados.append((candidate, cliente.public_url))
        return encontrados

    vistos: dict[int, tuple[LrclibLyrics, str]] = {}
    for candidate, servidor in await LrclibServers.of(lrclib).every(de):
        vistos.setdefault(candidate.id, (candidate, servidor))
    return [
        Candidate(
            entry=entry,
            problem=validation_problem(entry, request, alias),
            fits=_fits_this_audio(entry, request),
            server=servidor,
        )
        for entry, servidor in vistos.values()
    ]


def has_lyric(entry: LrclibLyrics) -> bool:
    return _words(entry.synced_lyrics) or _words(entry.plain_lyrics)


def passes_validation(
    entry: LrclibLyrics, request: LyricRequest, alias: Sequence[str] = ()
) -> bool:
    return validation_problem(entry, request, alias) is None


def validation_problem(
    entry: LrclibLyrics, request: LyricRequest, alias: Sequence[str] = ()
) -> str | None:
    if not any(
        (
            artist_matches(artista, entry.artist_name)
            for artista in (request.artist, *alias)
        )
    ):
        return "artist"
    if not title_matches(request.title, entry.track_name):
        return "title"
    return None


def rejected_ids(valor: object) -> frozenset[int]:
    if not isinstance(valor, list):
        return frozenset()
    return frozenset(
        (
            item
            for item in valor
            if isinstance(item, int) and (not isinstance(item, bool))
        )
    )


def _sin_rechazados(
    candidates: Sequence[LrclibLyrics], rechazados: frozenset[int]
) -> list[LrclibLyrics]:
    return [candidate for candidate in candidates if candidate.id not in rechazados]


def _fits_this_audio(entry: LrclibLyrics, request: LyricRequest) -> bool:
    return (
        _synced_that_fits([entry], request, get_app_settings().lyrics_reuse_tolerance_s)
        is not None
    )


def _without_synced(
    valid: Sequence[LrclibLyrics], *, sung_elsewhere: bool = False
) -> LrclibLyrics | None:
    for candidate in valid:
        if _words(candidate.plain_lyrics):
            return replace(candidate, synced_lyrics=None)
    if sung_elsewhere or any((_words(candidate.synced_lyrics) for candidate in valid)):
        return None
    for candidate in valid:
        if not _words(candidate.synced_lyrics):
            return candidate
    return None


def _no_synced_fits(
    valid: Sequence[LrclibLyrics], request: LyricRequest, tolerance_s: float
) -> str:
    if request.duration_suspect:
        return f"{len(valid)} passed artist and title validation, but this file's duration is unreliable, so no synced lyric can be checked against it"
    lengths = sorted(
        {
            round(candidate.duration_s)
            for candidate in valid
            if candidate.duration_s is not None and _words(candidate.synced_lyrics)
        },
        key=lambda length: abs(length - request.duration_s),
    )
    if not lengths:
        return (
            f"{len(valid)} passed artist and title validation, none with a synced lyric"
        )
    if not length_differs(lengths[0], request.duration_s):
        return f"{len(valid)} passed artist and title validation, but the synced lyric of this length runs past the end of this file's {request.duration_s:.0f} s — another version"
    return f"{len(valid)} passed artist and title validation, but no synced lyric is within {tolerance_s:g} s of this file's {request.duration_s:.0f} s — the closest is {lengths[0]} s, another version"


def _fallback_detail(entry: LrclibLyrics) -> str:
    kind = "plain lyric" if _words(entry.plain_lyrics) else "entry"
    return f"no synced lyric of this version, so the {kind} of {entry.artist_name} — {entry.track_name}"


def without_filler(entry: LrclibLyrics) -> LrclibLyrics:
    synced = _sin_cabecera(entry.synced_lyrics)
    plain = _sin_cabecera(entry.plain_lyrics)
    synced = None if is_filler_lyric(synced) else synced
    plain = None if is_filler_lyric(plain) else plain
    if (synced, plain) == (entry.synced_lyrics, entry.plain_lyrics):
        return entry
    return replace(entry, synced_lyrics=synced, plain_lyrics=plain)


def _sin_cabecera(texto: str | None) -> str | None:
    if not texto:
        return texto
    cuerpo = strip_lrc_header(texto)
    if cuerpo.strip() == texto.strip():
        return texto
    return cuerpo.strip("\n") or None


def _classify(entry: LrclibLyrics, trace: Trace) -> _Outcome:
    limpia = without_filler(entry)
    if limpia != entry:
        if limpia.synced_lyrics is None and limpia.plain_lyrics is None:
            trace.add(
                STAGE_FILLER,
                PENDING,
                "LRCLIB's lyric is filler, not words to sing — kept as a possible instrumental for you to confirm",
            )
        else:
            trace.add(
                STAGE_FILLER, SKIP, "LRCLIB's synced lyric is filler, not words to sing"
            )
        entry = limpia
    if entry.synced_lyrics:
        status = LyricsStatus.SYNCED
    elif entry.plain_lyrics:
        status = LyricsStatus.PLAIN
    elif entry.instrumental:
        status = LyricsStatus.INSTRUMENTAL
    else:
        status = LyricsStatus.POSSIBLE_INSTRUMENTAL
    return _Outcome(status, entry, LyricsSource.LRCLIB, trace)


def _looks_like_medley(title: str) -> bool:
    lowered = title.lower()
    return any((marker in lowered for marker in get_app_settings().medley_markers))


async def _linked_lyrics(file_ids: Sequence[int]) -> Lyrics | None:
    async with session_scope() as session:
        letras = list(
            await session.scalars(
                select(Lyrics)
                .join(FileLyrics, FileLyrics.lyrics_id == Lyrics.id)
                .where(in_values(FileLyrics.file_id, file_ids))
            )
        )
    return max(letras, key=lambda letra: _quality(letra.status), default=None)


async def _inherited_lyrics(file_ids: Sequence[int]) -> Lyrics | None:
    async with session_scope() as session:
        tracks = set(
            await session.scalars(
                select(File.track_id).where(
                    in_values(File.id, file_ids), File.track_id.is_not(None)
                )
            )
        )
        if not tracks:
            return None
        return await session.scalar(
            select(Lyrics)
            .join(FileLyrics, FileLyrics.lyrics_id == Lyrics.id)
            .join(File, File.id == FileLyrics.file_id)
            .where(
                in_values(File.track_id, tracks),
                ~in_values(File.id, file_ids),
                Lyrics.status.in_(_DONABLE),
            )
            .order_by(
                case(
                    (Lyrics.source == LyricsSource.MANUAL, 0),
                    (Lyrics.source == LyricsSource.MANUAL_EXTERNAL, 1),
                    else_=2,
                ),
                case((Lyrics.status == LyricsStatus.SYNCED, 0), else_=1),
                Lyrics.checked_at.desc().nulls_last(),
                Lyrics.id.desc(),
            )
            .limit(1)
        )


def reuse_gap(existing: Lyrics, duration_s: float) -> float | None:
    if existing.status is not LyricsStatus.SYNCED:
        return None
    gap = existing.duration_s - duration_s
    if abs(gap) <= get_app_settings().lyrics_reuse_tolerance_s:
        return None
    return round(gap, 1)


async def _load_existing(identity: tuple[str, str, int]) -> Lyrics | None:
    artist_norm, title_norm, duration_s = identity
    async with session_scope() as session:
        return await session.scalar(
            select(Lyrics).where(
                Lyrics.artist_norm == artist_norm,
                Lyrics.title_norm == title_norm,
                Lyrics.duration_s == duration_s,
            )
        )


def next_retry_at(
    existing: Lyrics, *, sin_duracion_fiable: bool = False
) -> datetime | None:
    settings = get_app_settings()
    if existing.status in _TERMINAL:
        return None
    if existing.source in HUMAN_SOURCES and (
        existing.status is not LyricsStatus.PLAIN
        or existing.synced_offer is not None
        or existing.synced_offer_declined_at is not None
    ):
        return None
    if existing.status is LyricsStatus.PLAIN:
        if not settings.upgrade_plain_to_synced or sin_duracion_fiable:
            return None
        days = settings.plain_upgrade_retry_days
    else:
        days = settings.lyrics_retry_days
    if existing.checked_at is None:
        return utcnow()
    return existing.checked_at + timedelta(days=days)


def _should_retry(existing: Lyrics, *, sin_duracion_fiable: bool = False) -> bool:
    due = next_retry_at(existing, sin_duracion_fiable=sin_duracion_fiable)
    return due is not None and due <= utcnow()


def _quality(status: LyricsStatus) -> int:
    return _QUALITY.get(status, 0)


async def _store(
    request: LyricRequest,
    outcome: _Outcome,
    result: ResolveResult,
    *,
    force: ForceOptions | None = None,
) -> tuple[int, bool]:
    artist_norm, title_norm, duration_s = request.identity
    async with session_scope() as session:
        row = await session.scalar(
            select(Lyrics).where(
                Lyrics.artist_norm == artist_norm,
                Lyrics.title_norm == title_norm,
                Lyrics.duration_s == duration_s,
            )
        )
        if row is None:
            row = Lyrics(
                artist_norm=artist_norm, title_norm=title_norm, duration_s=duration_s
            )
            session.add(row)
            previous = None
            era_suya = False
        else:
            previous = row.status
            era_suya = row.source in HUMAN_SOURCES
        id_anterior = row.lrclib_id
        row.artist = request.artist
        row.title = request.title
        row.album = request.album
        row.checked_at = utcnow()
        row.attempts = (row.attempts or 0) + 1
        row.match_trace = outcome.trace.as_json()
        downgrade_allowed = (
            force is not None
            and force.allow_downgrade
            and (_quality(outcome.status) > 0)
        )
        reemplaza_lo_suyo = era_suya and force is not None and force.replace_manual
        worse = previous is not None and (
            _quality(outcome.status) < _quality(previous)
            if reemplaza_lo_suyo
            else _quality(outcome.status) <= _quality(previous)
        )
        cuadra_ahora = (
            not era_suya
            and outcome.status is LyricsStatus.SYNCED
            and (outcome.entry is not None)
            and (outcome.entry.id != id_anterior)
            and _fits_this_audio(outcome.entry, request)
        )
        duda = (
            version_doubt(
                outcome.entry.synced_lyrics,
                request.duration_s,
                outcome.entry.duration_s,
            )
            if outcome.status is LyricsStatus.SYNCED and outcome.entry is not None
            else None
        )
        sube_con_duda = (
            force is None and previous is LyricsStatus.PLAIN and (duda is not None)
        )
        if era_suya and force is None:
            if (
                previous is LyricsStatus.PLAIN
                and outcome.status is LyricsStatus.SYNCED
                and (outcome.entry is not None)
                and outcome.entry.synced_lyrics
                and (duda is None)
                and _fits_this_audio(outcome.entry, request)
            ):
                row.synced_offer = {
                    "synced": sort_verses(outcome.entry.synced_lyrics),
                    "lrclib_id": outcome.entry.id or None,
                    "server": outcome.server,
                    "duration_s": outcome.entry.duration_s,
                }
                result.offered += 1
            await session.flush()
            result.unchanged += 1
            return (row.id, False)
        if worse and (not downgrade_allowed) and (not cuadra_ahora) or sube_con_duda:
            await session.flush()
            result.unchanged += 1
            return (row.id, False)
        row.status = outcome.status
        if outcome.entry is not None:
            row.lrclib_id = outcome.entry.id or None
            row.lrclib_server = outcome.server
            if outcome.server and outcome.status in (
                LyricsStatus.SYNCED,
                LyricsStatus.PLAIN,
            ):
                nombre = server_label(outcome.server)
                result.by_server[nombre] = result.by_server.get(nombre, 0) + 1
            row.synced_content = (
                sort_verses(outcome.entry.synced_lyrics)
                if outcome.entry.synced_lyrics
                else outcome.entry.synced_lyrics
            )
            row.plain_content = outcome.entry.plain_lyrics
            row.lrclib_duration_s = outcome.entry.duration_s
        if outcome.status is not LyricsStatus.REVIEW:
            row.source = outcome.source
        row.version_doubt = duda
        await session.flush()
        _count(outcome.status, result)
        if previous is LyricsStatus.PLAIN and outcome.status is LyricsStatus.SYNCED:
            result.upgraded += 1
        return (row.id, True)


def _count(status: LyricsStatus, result: ResolveResult) -> None:
    match status:
        case LyricsStatus.SYNCED:
            result.synced += 1
        case LyricsStatus.PLAIN:
            result.plain += 1
        case LyricsStatus.INSTRUMENTAL:
            result.instrumental += 1
        case LyricsStatus.POSSIBLE_INSTRUMENTAL:
            result.possible_instrumental += 1
        case LyricsStatus.MEDLEY:
            result.medley += 1
        case LyricsStatus.REVIEW:
            result.review += 1
        case _:
            result.not_found += 1


async def _link(
    group: _Group,
    lyrics_id: int,
    result: ResolveResult,
    *,
    mark_for_write: bool = True,
    duration_gap_s: float | None = None,
) -> None:
    async with session_scope() as session:
        lyrics = await session.get(Lyrics, lyrics_id)
        writable = lyrics is not None and is_writable(lyrics.source, lyrics.status)
        for file_id in group.file_ids:
            existing = await session.scalar(
                select(FileLyrics).where(FileLyrics.file_id == file_id)
            )
            if existing is not None:
                existing.lyrics_id = lyrics_id
                existing.duration_gap_s = duration_gap_s
                if mark_for_write and writable:
                    existing.pending_write = True
                continue
            session.add(
                FileLyrics(
                    file_id=file_id,
                    lyrics_id=lyrics_id,
                    pending_write=writable and mark_for_write,
                    duration_gap_s=duration_gap_s,
                )
            )
            result.linked += 1


async def _finish(result: ResolveResult, *, message_key: str | None) -> ResolveResult:
    async with session_scope() as session:
        await record_action(
            session,
            ActionType.LYRICS_LOOKUP_RUN,
            detail={
                "event": "resolve_run",
                "status": result.status.value,
                "files_considered": result.files_considered,
                "skipped_existing_lrc": result.skipped_existing_lrc,
                "groups": result.groups,
                "queries": result.queries,
                "reused": result.reused,
                "synced": result.synced,
                "plain": result.plain,
                "instrumental": result.instrumental,
                "possible_instrumental": result.possible_instrumental,
                "not_found": result.not_found,
                "medley": result.medley,
                "review": result.review,
                "upgraded": result.upgraded,
                "offered": result.offered,
                "unchanged": result.unchanged,
                "unresolvable": result.unresolvable,
            },
        )
        if message_key is not None:
            await raise_message(
                session,
                message_key,
                level=MessageLevel.WARNING,
                detail={"detail": result.message},
            )
        else:
            await clear_message(session, MESSAGE_LRCLIB_DOWN)
    if result.linked:
        request_coverage_snapshot(f"{result.linked} lyric(s) resolved")
    return result


async def propagate_to_same_recording(file_ids: Sequence[int]) -> list[int]:
    if not file_ids:
        return []
    async with session_scope() as session:
        hashes = list(
            await session.scalars(
                select(File.audio_hash)
                .join(FileLyrics, FileLyrics.file_id == File.id)
                .join(Lyrics, Lyrics.id == FileLyrics.lyrics_id)
                .where(
                    in_values(File.id, file_ids),
                    File.audio_hash.is_not(None),
                    Lyrics.status.in_(_DONABLE),
                )
            )
        )
        if not hashes:
            return []
        siblings = list(
            await session.execute(
                select(File.id, File.audio_hash)
                .outerjoin(FileLyrics, FileLyrics.file_id == File.id)
                .where(
                    in_values(File.audio_hash, hashes),
                    File.status == FileStatus.PRESENT,
                    File.catalog_status == CatalogStatus.CATALOGED,
                    FileLyrics.id.is_(None),
                )
            )
        )
        if not siblings:
            return []
        lyric_of: dict[str, tuple[int, float | None]] = {}
        mejor: dict[str, int] = {}
        for audio_hash, lyrics_id, gap, status in await session.execute(
            select(
                File.audio_hash,
                FileLyrics.lyrics_id,
                FileLyrics.duration_gap_s,
                Lyrics.status,
            )
            .join(FileLyrics, FileLyrics.file_id == File.id)
            .join(Lyrics, Lyrics.id == FileLyrics.lyrics_id)
            .where(
                in_values(File.id, file_ids),
                in_values(File.audio_hash, hashes),
                Lyrics.status.in_(_DONABLE),
            )
        ):
            if _quality(status) > mejor.get(audio_hash, -1):
                mejor[audio_hash] = _quality(status)
                lyric_of[audio_hash] = (lyrics_id, gap)
        linked = []
        for file_id, audio_hash in siblings:
            found = lyric_of.get(audio_hash)
            if found is None:
                continue
            lyrics_id, gap = found
            session.add(
                FileLyrics(
                    file_id=file_id,
                    lyrics_id=lyrics_id,
                    pending_write=True,
                    duration_gap_s=gap,
                )
            )
            linked.append(file_id)
    if linked:
        log.info(
            "%d more files share these recordings and had no lyric; linked", len(linked)
        )
    return linked


__all__ = [
    "MESSAGE_LRCLIB_DOWN",
    "TASK_NAME",
    "ForceOptions",
    "LyricRequest",
    "ResearchPreview",
    "ResolveResult",
    "preview_research",
    "propagate_to_same_recording",
    "resolve_lyrics",
]


async def sin_duracion_fiable(session: AsyncSession, lyrics_id: int) -> bool:
    fiable = await session.scalar(
        select(FileLyrics.file_id)
        .join(File, File.id == FileLyrics.file_id)
        .where(FileLyrics.lyrics_id == lyrics_id, File.duration_suspect.is_(False))
        .limit(1)
    )
    if fiable is not None:
        return False
    return (
        await session.scalar(
            select(FileLyrics.file_id).where(FileLyrics.lyrics_id == lyrics_id).limit(1)
        )
        is not None
    )
