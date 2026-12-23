from __future__ import annotations
import asyncio
from collections.abc import Sequence
from sqlalchemy import select
from app.core.settings_store import get_app_settings
from app.db.base import in_values
from app.db.enums import NO_LYDARR_LYRIC, CatalogStatus, FileStatus, LyricsStatus
from app.db.models import File, FileLyrics, Lyrics
from app.db.session import session_scope
from app.services import lrc_ajeno, mundos, presencia
from app.services.lrc import txt_path_for
from app.services.rutas import downed_roots, is_own_root, local_roots, path_key, root_of

_CEDER_CADA = 200


def txt_se_mira(
    ruta: str,
    catalogo: CatalogStatus,
    vinculo: int | None,
    estado: LyricsStatus | None,
    con_letra: bool | None,
    sin_busqueda_propia: bool,
) -> bool:
    if not mundos.in_lookup_scope(ruta, catalogo, manual=True):
        return False
    if vinculo is None:
        return sin_busqueda_propia and is_own_root(ruta)
    if con_letra:
        return True
    return estado in NO_LYDARR_LYRIC


async def note_foreign_txt(file_ids: Sequence[int] | None = None) -> int:
    if file_ids is not None and (not file_ids):
        return 0
    caidas = await asyncio.to_thread(downed_roots)
    consulta = (
        select(
            File.id,
            File.path,
            File.foreign_txt_fingerprint,
            File.catalog_status,
            FileLyrics.id,
            FileLyrics.lrc_path,
            Lyrics.status,
            Lyrics.synced_content.is_not(None) | Lyrics.plain_content.is_not(None),
        )
        .outerjoin(FileLyrics, FileLyrics.file_id == File.id)
        .outerjoin(Lyrics, Lyrics.id == FileLyrics.lyrics_id)
        .where(File.status == FileStatus.PRESENT)
    )
    async with session_scope() as session:
        if file_ids is None:
            candidates = list(await session.execute(consulta))
        else:
            candidates = list(
                await session.execute(consulta.where(in_values(File.id, file_ids)))
            )
    sin_busqueda_propia = not get_app_settings().search_own_collection
    raices = local_roots()
    hallados = 0
    for indice, (
        file_id,
        audio_path,
        antes,
        catalogo,
        vinculo,
        escrita,
        estado,
        con_letra,
    ) in enumerate(candidates):
        if indice % _CEDER_CADA == 0:
            await asyncio.sleep(0)
        raiz = root_of(audio_path, roots=raices)
        if raiz is None or raiz in caidas:
            continue
        txt = txt_path_for(audio_path)
        huella = None
        nombrado = escrita is not None and path_key(escrita) == path_key(txt)
        if (
            txt_se_mira(
                audio_path, catalogo, vinculo, estado, con_letra, sin_busqueda_propia
            )
            and (not nombrado)
            and (
                await asyncio.to_thread(presencia.presence, txt, follow_symlinks=False)
                not in (presencia.Presence.ABSENT, presencia.Presence.UNKNOWN)
            )
        ):
            leido = await asyncio.to_thread(lrc_ajeno.read_foreign, txt)
            huella = leido[0] if leido is not None else None
        if huella is not None:
            hallados += 1
        if huella != antes:
            async with session_scope() as session:
                item = await session.get(File, file_id)
                if item is not None:
                    item.foreign_txt_fingerprint = huella
    return hallados
