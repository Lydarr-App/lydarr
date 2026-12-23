from __future__ import annotations
from typing import Annotated, Any
from fastapi import APIRouter, Body, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import and_, delete, func, select
from app.api.deps import Pagination, Session, page_head
from app.clients.lrclib import (
    SERVICE_NAME,
    LrclibClient,
    LrclibError,
    LrclibServers,
    LrclibUnavailable,
    entry_url,
    server_label,
)
from app.core.circuito import CircuitBreaker
from app.core.registro import get_logger
from app.core.settings_store import (
    get_app_settings,
    lrclib_servers,
    lrclib_servers_after,
    setting_problem,
)
from app.db.base import RowId, utcnow
from app.db.enums import (
    HUMAN_SOURCES,
    NEEDS_REVIEW_STATUSES,
    ActionType,
    EntityType,
    FileStatus,
    LyricsSource,
    LyricsStatus,
    VersionDoubt,
)
from app.db.models import File, FileLyrics, Lyrics
from app.db.models.lyrics import awaiting_decision
from app.processes.p4_letras import (
    LyricRequest,
    fresh_candidates,
    has_lyric,
    passes_validation,
    rejected_ids,
    without_filler,
)
from app.services import credenciales
from app.services.alias_artista import aliases_for
from app.services.filtro_texto import every_word_in, search_words
from app.services.historial import record_action
from app.services.lrc import lyric_fingerprint, lyric_problem, parse_lrc, sort_verses
from app.services.lrc_ajeno import only_timing
from app.services.otra_version import version_doubt
from app.services.traza import MATCH, STAGE_CHOSEN, Trace

log = get_logger("LyricsReview")
router = APIRouter(tags=["lyrics"])


@router.get("/lyrics/{lyrics_id}", summary="One lyric")
async def get_lyrics(lyrics_id: RowId, session: Session) -> dict[str, Any]:
    row = await session.get(Lyrics, lyrics_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lyric not found")
    return _serialize(row)


@router.put("/lyrics/{lyrics_id}", summary="Save a lyric edited by hand")
async def update_lyrics(
    lyrics_id: RowId,
    session: Session,
    synced: Annotated[str | None, Body(embed=True)] = None,
    plain: Annotated[str | None, Body(embed=True)] = None,
) -> dict[str, Any]:
    row = await session.get(Lyrics, lyrics_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lyric not found")
    if synced is None and plain is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No content was sent")
    for etiqueta, texto in (("synced", synced), ("plain", plain)):
        problema = lyric_problem(texto)
        if problema is not None:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, f"The {etiqueta} lyric {problema}."
            )
    if synced is not None:
        row.synced_content = synced or None
    if plain is not None:
        row.plain_content = plain or None
    document = parse_lrc(row.synced_content or row.plain_content or "")
    row.status = LyricsStatus.SYNCED if document.is_synced else LyricsStatus.PLAIN
    row.source = LyricsSource.MANUAL
    row.version_doubt = None
    row.provenance_doubt = None
    row.checked_at = utcnow()
    links = list(
        await session.scalars(select(FileLyrics).where(FileLyrics.lyrics_id == row.id))
    )
    for link in links:
        link.pending_write = True
    await record_action(
        session,
        ActionType.LYRICS_EDITED,
        entity_type=EntityType.LYRICS,
        entity_id=row.id,
        detail={"event": "edited_by_user", "files": len(links)},
    )
    await session.commit()
    return _serialize(row)


@router.get("/review", summary="Lyrics waiting for a decision")
async def review_queue(
    session: Session,
    page: Pagination,
    kind: Annotated[str, Query(max_length=40)] = "",
    q: Annotated[str, Query(max_length=500)] = "",
) -> dict[str, Any]:
    condition = awaiting_decision()
    by_kind = await _review_by_kind(session, condition)
    if kind:
        condition = and_(condition, _of_kind(kind))
    condition = and_(
        condition, every_word_in(search_words(q), Lyrics.artist_norm, Lyrics.title_norm)
    )
    total = await session.scalar(
        select(func.count()).select_from(Lyrics).where(condition)
    )
    rows = list(
        await session.scalars(
            select(Lyrics)
            .where(condition)
            .order_by(Lyrics.checked_at.desc())
            .limit(page.limit)
            .offset(page.offset)
        )
    )
    items = []
    for row in rows:
        files = list(
            await session.execute(
                select(
                    File.id,
                    File.path,
                    File.duration_s,
                    File.audio_hash,
                    File.codec,
                    File.bitrate,
                    File.sample_rate,
                    File.bit_depth,
                )
                .join(FileLyrics, FileLyrics.file_id == File.id)
                .where(FileLyrics.lyrics_id == row.id)
            )
        )
        items.append(
            {
                **_serialize(row, with_content=False),
                "kind": _kind_of(
                    row.status,
                    row.version_doubt,
                    row.synced_offer is not None,
                    row.provenance_doubt is not None,
                ),
                "files": [
                    {
                        "id": file_id,
                        "path": path,
                        "duration_s": duration,
                        "audio_hash": audio_hash,
                        "codec": codec,
                        "bitrate": bitrate,
                        "sample_rate": sample_rate,
                        "bit_depth": bit_depth,
                    }
                    for file_id, path, duration, audio_hash, codec, bitrate, sample_rate, bit_depth in files
                ],
            }
        )
    return {
        **page_head(total, page),
        "kind": kind,
        "q": q,
        "by_kind": by_kind,
        "items": items,
    }


@router.get("/review/misaligned", summary="Files whose inherited lyric may not line up")
async def review_misaligned(session: Session, page: Pagination) -> dict[str, Any]:
    pares = await _misaligned_pairs(session, page)
    return {**page_head(pares["total"], page), "items": pares["items"]}


async def _review_by_kind(session: Session, condition: Any) -> dict[str, int]:
    cuenta: dict[str, int] = {}
    oferta = Lyrics.synced_offer.is_not(None)
    procedencia = Lyrics.provenance_doubt.is_not(None)
    for estado, duda, ofrecida, dudosa, total in await session.execute(
        select(Lyrics.status, Lyrics.version_doubt, oferta, procedencia, func.count())
        .where(condition)
        .group_by(Lyrics.status, Lyrics.version_doubt, oferta, procedencia)
    ):
        clave = _kind_of(estado, duda, bool(ofrecida), bool(dudosa))
        cuenta[clave] = cuenta.get(clave, 0) + total
    return cuenta


SYNCED_AVAILABLE = "synced_available"
PROVENANCE_DOUBT = "provenance_doubt"


def _kind_of(
    estado: LyricsStatus,
    duda: VersionDoubt | None,
    ofrecida: bool,
    dudosa: bool = False,
) -> str:
    if dudosa:
        return PROVENANCE_DOUBT
    if ofrecida:
        return SYNCED_AVAILABLE
    return (duda or estado).value


def _of_kind(kind: str) -> Any:
    if kind == PROVENANCE_DOUBT:
        return Lyrics.provenance_doubt.is_not(None)
    if kind == SYNCED_AVAILABLE:
        return Lyrics.synced_offer.is_not(None)
    if kind in VersionDoubt:
        return Lyrics.version_doubt == VersionDoubt(kind)
    if kind in NEEDS_REVIEW_STATUSES:
        return Lyrics.status == LyricsStatus(kind)
    raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown kind of case.")


async def _misaligned_pairs(session: Session, page: Pagination) -> dict[str, Any]:
    condition = and_(
        FileLyrics.duration_gap_s.is_not(None), File.status == FileStatus.PRESENT
    )
    total = await session.scalar(
        select(func.count())
        .select_from(FileLyrics)
        .join(File, File.id == FileLyrics.file_id)
        .where(condition)
    )
    rows = list(
        await session.execute(
            select(
                File.id,
                File.duration_s,
                FileLyrics.lyrics_id,
                FileLyrics.duration_gap_s,
                Lyrics.artist,
                Lyrics.title,
                Lyrics.duration_s,
            )
            .join(FileLyrics, FileLyrics.file_id == File.id)
            .join(Lyrics, Lyrics.id == FileLyrics.lyrics_id)
            .where(condition)
            .order_by(func.abs(FileLyrics.duration_gap_s).desc())
            .limit(page.limit)
            .offset(page.offset)
        )
    )
    return {
        "total": total or 0,
        "items": [
            {
                "file_id": file_id,
                "file_duration_s": file_duration,
                "lyrics_id": lyrics_id,
                "duration_gap_s": gap,
                "artist": artist,
                "title": title,
                "lyrics_duration_s": lyrics_duration,
            }
            for file_id, file_duration, lyrics_id, gap, artist, title, lyrics_duration in rows
        ],
    }


async def _peticion(session: Session, row: Lyrics) -> LyricRequest:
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


def _caso_en_cola(row: Lyrics | None) -> Lyrics:
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    if not row.awaits_decision:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This lyric is not waiting for a decision, so nothing was changed.",
        )
    return row


@router.get(
    "/review/{lyrics_id}/candidates", summary="LRCLIB candidates for a case, asked now"
)
async def review_candidates(lyrics_id: RowId, session: Session) -> dict[str, Any]:
    row = _caso_en_cola(await session.get(Lyrics, lyrics_id))
    return await _candidatos(session, row)


async def _letra_elegible(session: Session, lyrics_id: int) -> Lyrics:
    from app.services.comparar_lrc import lyric_can_be_chosen

    row = await session.get(Lyrics, lyrics_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lyric not found")
    if row.source in HUMAN_SOURCES:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "You made this lyric, so it is not replaced from here. Search again can replace it, asking first.",
        )
    if not await lyric_can_be_chosen(session, row):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "No file of this lyric can receive one, so nothing was changed.",
        )
    return row


@router.get(
    "/lyrics/{lyrics_id}/candidates", summary="LRCLIB candidates for a lyric, asked now"
)
async def lyrics_candidates(lyrics_id: RowId, session: Session) -> dict[str, Any]:
    return await _candidatos(session, await _letra_elegible(session, lyrics_id))


@router.post("/lyrics/{lyrics_id}/pick", summary="Use another LRCLIB candidate")
async def pick_lyrics(
    lyrics_id: RowId,
    session: Session,
    lrclib_id: Annotated[RowId | None, Body(embed=True)] = None,
) -> dict[str, Any]:
    row = await _letra_elegible(session, lyrics_id)
    antes, duda = (row.status, row.version_doubt)
    await _elegir(session, row, lrclib_id, donde="from the track")
    row.checked_at = utcnow()
    await record_action(
        session,
        ActionType.REVIEW_RESOLVED,
        entity_type=EntityType.LYRICS,
        entity_id=row.id,
        detail={
            "decision": "pick",
            "status": row.status.value,
            "lrclib_id": row.lrclib_id,
            "from": antes.value,
            **({"doubt": duda.value} if duda is not None else {}),
        },
    )
    await session.commit()
    escritas = await _escribir_ya(session, row)
    return {**_serialize(row, with_content=False), "written": escritas}


async def _candidatos(session: Session, row: Lyrics) -> dict[str, Any]:
    peticion = await _peticion(session, row)
    rechazados = rejected_ids(row.rejected_lrclib_ids)
    alias = await aliases_for(session, peticion.artist)
    try:
        async with LrclibServers(factory=LrclibClient) as lrclib:
            candidatos = await fresh_candidates(lrclib, peticion, alias)
    except LrclibUnavailable as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(error)) from error
    except LrclibError as error:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from error
    return {
        "duration_s": peticion.duration_s,
        "duration_suspect": peticion.duration_suspect,
        "items": [
            {
                "lrclib_id": c.entry.id,
                "url": entry_url(c.entry.id, c.server),
                "artist": c.entry.artist_name,
                "title": c.entry.track_name,
                "album": c.entry.album_name,
                "duration_s": c.entry.duration_s,
                "gap_s": None
                if c.entry.duration_s is None
                else round(c.entry.duration_s - peticion.duration_s, 1),
                "synced": without_filler(c.entry).synced_lyrics,
                "plain": without_filler(c.entry).plain_lyrics,
                "instrumental": c.entry.instrumental,
                "valid": c.valid,
                "reason": c.problem,
                "fits": c.fits,
                "rejected": c.entry.id in rechazados,
                "current": c.entry.id == row.lrclib_id,
            }
            for c in candidatos
        ],
    }


@router.post("/review/{lyrics_id}", summary="Resolve a lyric waiting for a decision")
async def resolve_review(
    lyrics_id: RowId,
    session: Session,
    decision: Annotated[str, Body(embed=True)],
    lrclib_id: Annotated[RowId | None, Body(embed=True)] = None,
) -> dict[str, Any]:
    row = await session.get(Lyrics, lyrics_id)
    row = _caso_en_cola(row)
    duda = row.version_doubt
    if row.provenance_doubt is not None:
        if decision not in _DE_PROCEDENCIA:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "Say whether it is yours first: that is what a lyric signed as yours that does not check out asks for.",
            )
        return await _decidir_procedencia(session, row, decision)
    if decision in _DE_PROCEDENCIA:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "That decision is only for a lyric signed as yours that does not check out.",
        )
    if row.synced_offer is not None:
        if decision not in _DE_OFERTA:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "Use the synced one or keep yours: that is what a synced version of your plain lyric asks for.",
            )
        return await _decidir_oferta(session, row, decision)
    if decision in _DE_OFERTA:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "That decision is only for a synced version of your plain lyric.",
        )
    if duda is not None and decision not in _DE_VERSION | {"pick"}:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Keep it, use the plain one, choose another or remove it: that is what a lyric that may be from another version asks for.",
        )
    if decision in _PISAN and row.source in HUMAN_SOURCES:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "You made this lyric, so it is not replaced from here. Search again can replace it, asking first.",
        )
    if decision in _DE_VERSION and (duda is None or row.source in HUMAN_SOURCES):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "That decision is only for a synced lyric that may be from another version.",
        )
    match decision:
        case "instrumental":
            row.status = LyricsStatus.INSTRUMENTAL_CONFIRMED
            row.synced_content = None
            row.plain_content = None
            for link in await session.scalars(
                select(FileLyrics).where(FileLyrics.lyrics_id == row.id)
            ):
                link.pending_write = True
                link.retire_file = False
        case "not_a_cover":
            row.status = LyricsStatus.NOT_A_COVER
        case "accept":
            if not (row.synced_content or row.plain_content):
                raise HTTPException(
                    status.HTTP_400_BAD_REQUEST, "The case has no content to accept"
                )
            document = parse_lrc(row.synced_content or row.plain_content or "")
            row.status = (
                LyricsStatus.SYNCED if document.is_synced else LyricsStatus.PLAIN
            )
            row.source = row.source or LyricsSource.LRCLIB
            for link in await session.scalars(
                select(FileLyrics).where(FileLyrics.lyrics_id == row.id)
            ):
                link.pending_write = True
        case "reject":
            if row.lrclib_id is None:
                raise HTTPException(
                    status.HTTP_400_BAD_REQUEST,
                    "This case has no LRCLIB candidate to reject.",
                )
            row.rejected_lrclib_ids = sorted(
                rejected_ids(row.rejected_lrclib_ids) | {row.lrclib_id}
            )
            row.status = LyricsStatus.NOT_FOUND
            row.lrclib_id = None
            row.lrclib_server = None
            row.synced_content = None
            row.plain_content = None
            row.source = None
        case "search_now":
            return await _buscar_ahora(session, row)
        case "pick":
            await _elegir(session, row, lrclib_id, donde="in Lyrics Review")
        case "keep":
            row.version_doubt = None
        case "use_plain":
            _bajar_a_plana(row)
            for link in await session.scalars(
                select(FileLyrics).where(FileLyrics.lyrics_id == row.id)
            ):
                link.pending_write = True
        case "remove":
            if row.lrclib_id is not None:
                row.rejected_lrclib_ids = sorted(
                    rejected_ids(row.rejected_lrclib_ids) | {row.lrclib_id}
                )
            row.status = LyricsStatus.NOT_FOUND
            row.version_doubt = None
            row.lrclib_id = None
            row.lrclib_server = None
            row.synced_content = None
            row.plain_content = None
            row.source = None
            for link in await session.scalars(
                select(FileLyrics).where(FileLyrics.lyrics_id == row.id)
            ):
                link.pending_write = True
                link.retire_file = True
        case _:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown decision")
    row.checked_at = utcnow()
    await record_action(
        session,
        ActionType.REVIEW_RESOLVED,
        entity_type=EntityType.LYRICS,
        entity_id=row.id,
        detail={
            "decision": decision,
            "status": row.status.value,
            **({"lrclib_id": row.lrclib_id} if decision == "pick" else {}),
            **({"doubt": duda.value} if duda is not None else {}),
            **(
                {
                    "lyric_fingerprint": lyric_fingerprint(
                        row.synced_content, row.plain_content
                    )
                }
                if decision == "keep"
                else {}
            ),
        },
    )
    await session.commit()
    escritas = await _escribir_ya(session, row)
    return {**_serialize(row, with_content=False), "written": escritas}


async def _escribir_ya(session: Session, row: Lyrics, *, ajeno: bool = False) -> int:
    from app.processes import p6_escritura
    from app.services.tareas import TaskBusy

    archivos = list(
        await session.scalars(
            select(FileLyrics.file_id).where(
                FileLyrics.lyrics_id == row.id, FileLyrics.pending_write.is_(True)
            )
        )
    )
    if not archivos:
        return 0
    try:
        hecho = await p6_escritura.write_pending(
            file_ids=archivos, replace_foreign=ajeno
        )
    except TaskBusy:
        log.info(
            "The lyric of %r is decided; lyric writing is busy, so it is written on the next run",
            row.title,
        )
        return 0
    return hecho.written


async def _buscar_ahora(session: Session, row: Lyrics) -> dict[str, Any]:
    from app.services.pasadas import search_files
    from app.services.tareas import TaskBusy

    archivos = list(
        await session.scalars(
            select(FileLyrics.file_id)
            .join(File, File.id == FileLyrics.file_id)
            .where(FileLyrics.lyrics_id == row.id, File.status == FileStatus.PRESENT)
        )
    )
    if not archivos:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "No file of this case is on disk, so there is nothing to search for.",
        )
    await session.commit()
    try:
        resultado = await search_files(archivos, force=True)
    except TaskBusy as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    await session.refresh(row)
    await record_action(
        session,
        ActionType.REVIEW_RESOLVED,
        entity_type=EntityType.LYRICS,
        entity_id=row.id,
        detail={
            "decision": "search_now",
            "status": row.status.value,
            "written": resultado.get("written", 0),
        },
    )
    await session.commit()
    return {**_serialize(row, with_content=False), "search": resultado}


_PISAN = frozenset({"instrumental", "reject", "pick"})
_DE_VERSION = frozenset({"keep", "use_plain", "remove"})
_DE_OFERTA = frozenset({"use_synced", "keep_mine"})
_DE_PROCEDENCIA = frozenset({"its_mine", "not_mine"})


async def _decidir_procedencia(
    session: Session, row: Lyrics, decision: str
) -> dict[str, Any]:
    motivos = row.provenance_doubt or []
    if decision == "not_mine" and (not only_timing(motivos)):
        return await _no_es_tuya(session, row, motivos)
    row.provenance_doubt = None
    if decision == "not_mine":
        row.source = LyricsSource.IMPORT
        peticion = await _peticion(session, row)
        row.version_doubt = version_doubt(
            row.synced_content,
            peticion.duration_s,
            None,
            duration_suspect=peticion.duration_suspect,
        )
    row.checked_at = utcnow()
    await record_action(
        session,
        ActionType.REVIEW_RESOLVED,
        entity_type=EntityType.LYRICS,
        entity_id=row.id,
        detail={
            "decision": decision,
            "status": row.status.value,
            "doubt": PROVENANCE_DOUBT,
            "reasons": motivos,
        },
    )
    await session.commit()
    return _serialize(row, with_content=False)


async def _decidir_oferta(
    session: Session, row: Lyrics, decision: str
) -> dict[str, Any]:
    oferta = row.synced_offer or {}
    if decision == "keep_mine":
        row.synced_offer = None
        row.synced_offer_declined_at = utcnow()
        archivos: list[int] = []
    else:
        row.synced_content = oferta.get("synced")
        row.status = LyricsStatus.SYNCED
        row.source = LyricsSource.LRCLIB
        row.lrclib_id = oferta.get("lrclib_id")
        row.lrclib_server = oferta.get("server")
        row.lrclib_duration_s = oferta.get("duration_s")
        row.synced_offer = None
        enlaces = list(
            await session.scalars(
                select(FileLyrics).where(FileLyrics.lyrics_id == row.id)
            )
        )
        for link in enlaces:
            link.pending_write = True
        archivos = [link.file_id for link in enlaces]
    row.checked_at = utcnow()
    await record_action(
        session,
        ActionType.REVIEW_RESOLVED,
        entity_type=EntityType.LYRICS,
        entity_id=row.id,
        detail={
            "decision": decision,
            "status": row.status.value,
            "lrclib_id": oferta.get("lrclib_id"),
        },
    )
    await session.commit()
    escritas = await _escribir_ya(session, row, ajeno=True) if archivos else 0
    return {**_serialize(row, with_content=False), "written": escritas}


async def _no_es_tuya(
    session: Session, row: Lyrics, motivos: list[str]
) -> dict[str, Any]:
    vinculos = list(
        await session.scalars(select(FileLyrics).where(FileLyrics.lyrics_id == row.id))
    )
    archivos = [vinculo.file_id for vinculo in vinculos]
    for file_id in archivos:
        archivo = await session.get(File, file_id)
        if archivo is not None:
            archivo.capture_rejected = list(motivos)
    lyrics_id, estado = (row.id, row.status)
    for file_id in archivos:
        await record_action(
            session,
            ActionType.REVIEW_RESOLVED,
            entity_type=EntityType.FILE,
            entity_id=file_id,
            detail={
                "decision": "not_mine",
                "status": estado.value,
                "doubt": PROVENANCE_DOUBT,
                "reasons": motivos,
                "dropped": True,
            },
        )
    await session.execute(delete(FileLyrics).where(FileLyrics.lyrics_id == lyrics_id))
    await session.execute(delete(Lyrics).where(Lyrics.id == lyrics_id))
    await session.commit()
    return {"id": lyrics_id, "dropped": True, "files": archivos}


def _bajar_a_plana(row: Lyrics) -> None:
    plana = row.plain_content or parse_lrc(row.synced_content or "").plain_text
    if not plana.strip():
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "This lyric has no text to keep as plain."
        )
    row.plain_content = plana
    row.synced_content = None
    row.status = LyricsStatus.PLAIN
    row.version_doubt = None


async def _elegir(
    session: Session, row: Lyrics, lrclib_id: int | None, *, donde: str
) -> None:
    if lrclib_id is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a candidate first.")
    peticion = await _peticion(session, row)
    try:
        async with LrclibServers(factory=LrclibClient) as lrclib:
            entrada = await lrclib.first(lambda cliente: cliente.get_by_id(lrclib_id))
            servidor = lrclib.answered_by.public_url if lrclib.answered_by else None
    except LrclibUnavailable as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(error)) from error
    except LrclibError as error:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from error
    entrada = without_filler(entrada) if entrada is not None else None
    if entrada is None or not has_lyric(entrada):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "LRCLIB has no lyric under that candidate."
        )
    if not passes_validation(
        entrada, peticion, await aliases_for(session, peticion.artist)
    ):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "That candidate is filed under another artist or title, so it cannot be chosen here.",
        )
    row.lrclib_id = entrada.id
    row.lrclib_server = servidor
    row.synced_content = (
        sort_verses(entrada.synced_lyrics) if entrada.synced_lyrics else None
    )
    row.plain_content = entrada.plain_lyrics
    row.status = LyricsStatus.SYNCED if entrada.synced_lyrics else LyricsStatus.PLAIN
    row.source = LyricsSource.LRCLIB
    row.lrclib_duration_s = entrada.duration_s
    row.version_doubt = None
    traza = Trace()
    traza.add(
        STAGE_CHOSEN,
        MATCH,
        f"picked {donde} — {entrada.artist_name} — {entrada.track_name}",
    )
    row.match_trace = traza.as_json()
    restantes = rejected_ids(row.rejected_lrclib_ids) - {entrada.id}
    row.rejected_lrclib_ids = sorted(restantes) or None
    for link in await session.scalars(
        select(FileLyrics).where(FileLyrics.lyrics_id == row.id)
    ):
        link.pending_write = True


def _serialize(row: Lyrics, *, with_content: bool = True) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": row.id,
        "artist": row.artist,
        "title": row.title,
        "album": row.album,
        "duration_s": row.duration_s,
        "status": row.status,
        "source": row.source,
        "original_artist": row.original_artist,
        "lrclib_id": row.lrclib_id,
        "lrclib_duration_s": row.lrclib_duration_s,
        "version_doubt": row.version_doubt,
        "provenance_doubt": row.provenance_doubt,
        "checked_at": row.checked_at,
        "attempts": row.attempts,
    }
    if with_content:
        data["synced"] = row.synced_content
        data["plain"] = row.plain_content
        data["synced_offer"] = (row.synced_offer or {}).get("synced")
    return data


class LrclibServersOnScreen(BaseModel):
    mirrors: list[str] = []
    official: str


@router.post("/lrclib/test", summary="Check that each LRCLIB server answers")
async def test_lrclib(body: LrclibServersOnScreen | None = None) -> dict[str, Any]:
    servidores = lrclib_servers()
    if body is not None:
        try:
            cambios = credenciales.unmask_changes(
                {"lrclib_mirrors": body.mirrors, "lrclib_base_url": body.official},
                get_app_settings(),
            )
        except credenciales.BorrowedCredential as error:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)
            ) from error
        for campo, valor in cambios.items():
            problema = setting_problem(campo, valor)
            if problema is not None:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problema)
        servidores, problema = lrclib_servers_after(cambios)
        if problema is not None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problema)
    filas: list[dict[str, Any]] = []
    for url in servidores:
        nombre = server_label(url)
        try:
            async with LrclibClient(
                base_url=url,
                retries=0,
                circuit=CircuitBreaker(f"{SERVICE_NAME}-test {nombre}"),
            ) as cliente:
                await cliente.search(query="lydarr")
        except LrclibError as error:
            filas.append({"server": nombre, "reachable": False, "error": str(error)})
        else:
            filas.append({"server": nombre, "reachable": True, "error": None})
    return {"reachable": all((fila["reachable"] for fila in filas)), "servers": filas}
