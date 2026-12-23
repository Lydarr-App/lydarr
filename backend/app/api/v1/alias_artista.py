from __future__ import annotations
import asyncio
from typing import Any
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from app.api.deps import Session
from app.clients.lrclib import (
    LrclibClient,
    LrclibError,
    LrclibServers,
    LrclibUnavailable,
)
from app.db.base import RowId
from app.db.enums import ON_DISK
from app.db.models import File, FileLyrics, Lyrics
from app.processes.p4_letras import NOTHING_FOUND
from app.services import alias_artista
from app.services.mundos import in_lookup_scope
from app.services.normalizacion import normalize_text
from app.services.otros_nombres import find_other_names, missing_lyrics_hint
from app.services.pasadas import search_files
from app.services.tareas import TaskBusy

router = APIRouter(tags=["artist aliases"])
_buscando_nombres = asyncio.Lock()


def _fila(alias: Any) -> dict[str, Any]:
    return {
        "id": alias.id,
        "artist": alias.artist,
        "alias": alias.alias,
        "source": alias.source.value,
    }


@router.get("/artist-aliases", summary="Other names of artists, for LRCLIB")
async def list_aliases(session: Session) -> dict[str, Any]:
    return {"aliases": [_fila(a) for a in await alias_artista.all_aliases(session)]}


class AliasRequest(BaseModel):
    artist: str = Field(max_length=1000)
    alias: str = Field(max_length=1000)
    search: bool = False


async def _sin_letra_de(session: Any, artist_norm: str) -> list[int]:
    filas = await session.execute(
        select(File.id, File.path, File.catalog_status, File.tag_artist, Lyrics.status)
        .outerjoin(FileLyrics, FileLyrics.file_id == File.id)
        .outerjoin(Lyrics, Lyrics.id == FileLyrics.lyrics_id)
        .where(File.status.in_(ON_DISK), File.tag_artist.is_not(None))
    )
    return [
        file_id
        for file_id, path, catalogo, etiqueta, estado in filas
        if normalize_text(etiqueta) == artist_norm
        and (estado is None or estado in NOTHING_FOUND)
        and in_lookup_scope(path, catalogo, manual=True)
    ]


@router.post("/artist-aliases", summary="Add another name of an artist")
async def add_alias(body: AliasRequest, session: Session) -> dict[str, Any]:
    try:
        alias = await alias_artista.add_alias(session, body.artist, body.alias)
    except alias_artista.AliasError as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from error
    await session.commit()
    respuesta: dict[str, Any] = {"alias": _fila(alias)}
    if not body.search:
        return respuesta
    ids = await _sin_letra_de(session, alias.artist_norm)
    try:
        respuesta["search"] = await search_files(ids, force=True)
        respuesta["searched"] = True
    except TaskBusy:
        respuesta["searched"] = False
    respuesta["files"] = len(ids)
    return respuesta


@router.post(
    "/artists/{artist_id}/other-names",
    summary="Look on LRCLIB for another name of an artist",
)
async def other_names(artist_id: RowId, session: Session) -> dict[str, Any]:
    aviso = await missing_lyrics_hint(session, artist_id)
    if aviso is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This artist is not missing enough lyrics to look for another name.",
        )
    await session.rollback()
    if _buscando_nombres.locked():
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Lydarr is already looking for other names. Try again when it finishes.",
        )
    try:
        async with _buscando_nombres, LrclibServers(factory=LrclibClient) as lrclib:
            nombres, miradas = await find_other_names(lrclib, aviso)
    except LrclibUnavailable as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(error)) from error
    except LrclibError as error:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from error
    return {
        "artist": aviso.artist,
        "looked_at": miradas,
        "names": [nombre.as_json() for nombre in nombres],
    }


@router.delete("/artist-aliases/{alias_id}", summary="Remove another name of an artist")
async def remove_alias(alias_id: RowId, session: Session) -> dict[str, Any]:
    alias = await alias_artista.remove_alias(session, alias_id)
    if alias is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That alias does not exist.")
    await session.commit()
    return {"removed": alias_id}
