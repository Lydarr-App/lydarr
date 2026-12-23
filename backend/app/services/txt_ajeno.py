from __future__ import annotations
import asyncio
import unicodedata
from typing import Any
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.registro import get_logger
from app.db.base import utcnow
from app.db.enums import (
    NO_LYDARR_LYRIC,
    ActionType,
    DiscardReason,
    EntityType,
    LyricsSource,
    LyricsStatus,
)
from app.db.models import DiscardedFile, File, FileLyrics, Lyrics
from app.processes import p6_escritura
from app.processes.p4_letras import lyric_by_identity, lyric_identity_of
from app.services import descartes, lrc_ajeno
from app.services.comparar_lrc import can_search_again
from app.services.historial import record_action
from app.services.lrc import ISSUE_DENSITY, parse_lrc, strip_lrc_header, txt_path_for
from app.services.reciclaje import RecycleError, discard_file
from app.services.rutas import PathValidationError, path_key, validate_within_root
from app.services.tareas import TaskBusy

log = get_logger("ForeignText")


class ForeignTxtError(Exception):
    code: str | None = None


class SharedLyric(ForeignTxtError):
    code = "shared_lyric"


class NeedsConfirmation(ForeignTxtError):
    code = "density"


def _huella_actual(item: File) -> str | None:
    leido = lrc_ajeno.read_foreign(txt_path_for(item.path))
    return leido[0] if leido is not None else None


async def _comprobado(item: File) -> str:
    if item.foreign_txt_fingerprint is None:
        raise ForeignTxtError("There is no unknown .txt next to this file any more.")
    if await asyncio.to_thread(_huella_actual, item) != item.foreign_txt_fingerprint:
        raise ForeignTxtError(
            "The .txt next to this file changed since Lydarr looked at it, so nothing was changed. Look at it again."
        )
    return item.foreign_txt_fingerprint


async def keep(session: AsyncSession, item: File) -> dict[str, Any]:
    huella = await _comprobado(item)
    item.foreign_txt_kept = huella
    await record_action(
        session,
        ActionType.REVIEW_RESOLVED,
        entity_type=EntityType.FILE,
        entity_id=item.id,
        detail={"decision": "foreign_txt_kept", "path": str(txt_path_for(item.path))},
    )
    return {"decision": "keep"}


async def replace(session: AsyncSession, item: File) -> dict[str, Any]:
    await _comprobado(item)
    if not can_search_again(item):
        raise ForeignTxtError(
            "Lydarr does not write lyrics for this file: it is loose in Lidarr's folders, so nothing was changed."
        )
    link = await session.scalar(select(FileLyrics).where(FileLyrics.file_id == item.id))
    lyric = await session.get(Lyrics, link.lyrics_id) if link else None
    if lyric is None or not (lyric.synced_content or lyric.plain_content):
        raise ForeignTxtError("Lydarr has no lyric for this track to write.")
    txt = txt_path_for(item.path)
    if lyric.synced_content:
        try:
            apartado = await asyncio.to_thread(
                lambda: discard_file(validate_within_root(txt))
            )
        except RecycleError as error:
            raise ForeignTxtError(
                "The .txt could not be moved to the recycle bin, so nothing was changed. The logs say why."
            ) from error
        except PathValidationError as error:
            raise ForeignTxtError(
                "The .txt is not under a root folder Lydarr can resolve, so nothing was changed."
            ) from error
        destino = str(apartado.to) if apartado.to else None
        if destino is not None:
            await descartes.record(
                session,
                origin=str(txt),
                destination=destino,
                reason=DiscardReason.FOREIGN_TXT,
                file_id=item.id,
            )
    else:
        destino = await _escribir_la_plana(session, item, link)
    item.foreign_txt_fingerprint = None
    item.foreign_txt_kept = None
    await record_action(
        session,
        ActionType.REVIEW_RESOLVED,
        entity_type=EntityType.FILE,
        entity_id=item.id,
        detail={
            "decision": "foreign_txt_replaced",
            "path": str(txt),
            "recycled_to": destino,
        },
    )
    log.info("Replaced the unknown .txt next to %s", item.path)
    return {"decision": "replace", "wrote_lyric": not lyric.synced_content}


async def _escribir_la_plana(
    session: AsyncSession, item: File, link: FileLyrics
) -> str | None:
    link.pending_write = True
    await session.commit()
    ultima = await session.scalar(select(func.max(DiscardedFile.id))) or 0
    try:
        escrito = await p6_escritura.write_pending(
            file_ids=[item.id], replace_foreign=True
        )
    except TaskBusy as error:
        link.pending_write = False
        await session.commit()
        raise ForeignTxtError(
            "Lyric writing is busy right now, so nothing was changed. Try again in a moment."
        ) from error
    except Exception:
        link.pending_write = False
        await session.commit()
        raise
    if not (escrito.written or escrito.unchanged):
        link.pending_write = False
        await session.commit()
        raise ForeignTxtError(
            "Lydarr could not write its lyric over this .txt, so nothing was changed. The logs say why."
        )
    fila = await session.scalar(
        select(DiscardedFile)
        .where(
            DiscardedFile.id > ultima,
            DiscardedFile.origin_path == str(txt_path_for(item.path)),
            DiscardedFile.reason == DiscardReason.REPLACED,
        )
        .order_by(DiscardedFile.id.desc())
        .limit(1)
    )
    if fila is not None:
        fila.reason = DiscardReason.FOREIGN_TXT
    return None


async def _letra_nueva(session: AsyncSession, item: File) -> tuple[FileLyrics, Lyrics]:
    pedido = await lyric_identity_of(session, item)
    if pedido is None:
        raise ForeignTxtError(
            "This file has no artist tag or no readable length, and Lydarr files every lyric under both. Fix its tags first."
        )
    letra = await lyric_by_identity(session, pedido.identity)
    if letra is not None and (letra.synced_content or letra.plain_content):
        raise SharedLyric(
            "Lydarr already has a lyric for this song. Compare them first: choosing this file would change it for every file that shares it."
        )
    if letra is None:
        artist_norm, title_norm, duracion = pedido.identity
        letra = Lyrics(
            artist_norm=artist_norm,
            title_norm=title_norm,
            duration_s=duracion,
            artist=pedido.artist,
            title=pedido.title,
            status=LyricsStatus.NOT_FOUND,
        )
        session.add(letra)
        await session.flush()
    vinculo = FileLyrics(file_id=item.id, lyrics_id=letra.id, pending_write=False)
    session.add(vinculo)
    return (vinculo, letra)


async def _adoptar(
    session: AsyncSession, item: File, texto: str, *, confirmado: bool = False
) -> tuple[FileLyrics, Lyrics]:
    fila = await session.execute(
        select(FileLyrics, Lyrics)
        .join(Lyrics, Lyrics.id == FileLyrics.lyrics_id)
        .where(FileLyrics.file_id == item.id)
    )
    par = fila.first()
    if par is not None and (
        par[1].status not in NO_LYDARR_LYRIC
        or par[1].synced_content
        or par[1].plain_content
    ):
        raise ForeignTxtError(
            "Lydarr has a lyric for this file, so there is nothing to use this for."
        )
    if not texto.strip():
        raise ForeignTxtError("This file is empty.")
    if any((unicodedata.category(c) == "Cc" and c not in "\n\r\t" for c in texto)):
        raise ForeignTxtError("This file has control characters, so it is not a lyric.")
    documento = parse_lrc(texto)
    motivos = lrc_ajeno.not_for_this_audio(
        documento, item.duration_s, item.tag_title, item.tag_artist
    )
    if motivos == [ISSUE_DENSITY] and confirmado:
        motivos = []
    elif motivos == [ISSUE_DENSITY]:
        raise NeedsConfirmation(
            "There are more lines than usual for a song this long, so this may not be its lyric. Use it anyway if you know it is."
        )
    if motivos:
        raise ForeignTxtError(
            "This lyric does not check out against the audio ("
            + ", ".join(motivos)
            + "), so it was not used."
        )
    estado, sincronizada, plana = lrc_ajeno.imported_lyric(
        documento, strip_lrc_header(texto)
    )
    if sincronizada is None and plana is None:
        raise ForeignTxtError("This text is not a lyric Lydarr can use.")
    vinculo, letra = par if par is not None else await _letra_nueva(session, item)
    letra.status = estado
    letra.synced_content = sincronizada
    letra.plain_content = plana
    letra.source = LyricsSource.MANUAL_EXTERNAL
    letra.version_doubt = None
    letra.checked_at = utcnow()
    return (vinculo, letra)


async def use(
    session: AsyncSession, item: File, *, confirmado: bool = False
) -> dict[str, Any]:
    huella = await _comprobado(item)
    leido = await asyncio.to_thread(lrc_ajeno.read_foreign, txt_path_for(item.path))
    if leido is None:
        raise ForeignTxtError("The .txt next to this file cannot be read.")
    _huella, _cuerpo, _documento, texto = leido
    vinculo, letra = await _adoptar(session, item, texto, confirmado=confirmado)
    txt = txt_path_for(item.path)
    if letra.plain_content is not None:
        vinculo.lrc_path = str(txt)
        vinculo.lrc_path_lower = path_key(str(txt))
        vinculo.content_hash = huella
        vinculo.pending_write = False
        vinculo.retire_file = False
        item.foreign_txt_fingerprint = None
    else:
        vinculo.pending_write = True
    await _anotar_uso(
        session, item, "foreign_txt_used", str(txt), confirmado=confirmado
    )
    return {"decision": "use"}


async def _anotar_uso(
    session: AsyncSession,
    item: File,
    decision: str,
    ruta: str,
    *,
    confirmado: bool = False,
) -> None:
    detalle: dict[str, Any] = {"decision": decision, "path": ruta}
    if confirmado:
        detalle["confirmed_despite"] = ISSUE_DENSITY
    await record_action(
        session,
        ActionType.REVIEW_RESOLVED,
        entity_type=EntityType.FILE,
        entity_id=item.id,
        detail=detalle,
    )


ACTIONS = {"keep": keep, "replace": replace, "use": use}
