from __future__ import annotations
from collections import Counter
from dataclasses import dataclass, field
from typing import Any
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.clients.lrclib import LrclibClient, LrclibServers
from app.core.registro import acotado, get_logger
from app.core.settings_store import get_app_settings
from app.db.enums import FileStatus, LyricsStatus
from app.db.models import Album, File, FileLyrics, Lyrics, Track
from app.processes.p4_letras import NOTHING_FOUND, has_lyric
from app.services.alias_artista import aliases_for, usable_name
from app.services.normalizacion import (
    artist_matches,
    normalize_text,
    normalize_title,
    strip_trailing_suffixes,
    title_matches,
)
from app.services.otra_version import length_differs

log = get_logger("Aliases")
_SE_REPITE = 2
_PROPUESTOS = 3
_SIN_LETRA_QUE_BUSCAR = frozenset(
    {LyricsStatus.INSTRUMENTAL, LyricsStatus.INSTRUMENTAL_CONFIRMED}
)


@dataclass(frozen=True, slots=True)
class MissingLyrics:
    artist: str
    missing: int
    searched: int
    songs: dict[str, tuple[str, float]]

    def as_json(self) -> dict[str, Any]:
        return {
            "artist": self.artist,
            "missing": self.missing,
            "searched": self.searched,
        }


@dataclass(slots=True)
class OtherName:
    escritos: Counter[str] = field(default_factory=Counter)
    titulos: dict[str, str] = field(default_factory=dict)

    def as_json(self) -> dict[str, Any]:
        return {
            "name": self.escritos.most_common(1)[0][0],
            "songs": len(self.titulos),
            "titles": list(self.titulos.values()),
        }


async def missing_lyrics_hint(
    session: AsyncSession, artist_id: int
) -> MissingLyrics | None:
    ajustes = get_app_settings()
    filas = await session.execute(
        select(
            File.tag_artist,
            func.coalesce(Track.title, File.tag_title),
            File.duration_s,
            File.duration_suspect,
            Lyrics.status,
        )
        .join(Track, Track.id == File.track_id)
        .join(Album, Album.id == Track.album_id)
        .join(FileLyrics, FileLyrics.file_id == File.id)
        .join(Lyrics, Lyrics.id == FileLyrics.lyrics_id)
        .where(
            Album.artist_id == artist_id,
            File.status == FileStatus.PRESENT,
            File.tag_artist.is_not(None),
        )
        .order_by(File.id)
    )
    buscadas: dict[str, set[str]] = {}
    nombre: dict[str, str] = {}
    faltan: dict[str, set[str]] = {}
    preguntables: dict[str, dict[str, tuple[str, float]]] = {}
    for etiqueta, titulo, duracion, dudosa, estado in filas:
        norma = normalize_text(etiqueta)
        if not norma or not titulo or estado in _SIN_LETRA_QUE_BUSCAR:
            continue
        cancion = normalize_title(titulo)
        buscadas.setdefault(norma, set()).add(cancion)
        nombre.setdefault(norma, etiqueta)
        if estado in NOTHING_FOUND:
            faltan.setdefault(norma, set()).add(cancion)
            if duracion is not None and (not dudosa):
                preguntables.setdefault(norma, {}).setdefault(
                    cancion, (titulo, duracion)
                )
    for norma, canciones in sorted(
        preguntables.items(), key=lambda par: -len(faltan[par[0]])
    ):
        if len(canciones) < ajustes.alias_hint_min_songs:
            continue
        total = len(buscadas[norma])
        if 100 * len(faltan[norma]) < ajustes.alias_hint_min_pct * total:
            continue
        if await aliases_for(session, nombre[norma]):
            continue
        return MissingLyrics(
            artist=nombre[norma],
            missing=len(faltan[norma]),
            searched=total,
            songs=canciones,
        )
    return None


async def find_other_names(
    lrclib: LrclibServers, hint: MissingLyrics
) -> tuple[list[OtherName], int]:
    ajustes = get_app_settings()
    miradas = dict(list(hint.songs.items())[: ajustes.alias_lookup_songs_max])

    async def de(cliente: LrclibClient) -> list[tuple[str, str, str]]:
        coinciden: list[tuple[str, str, str]] = []
        for clave, (titulo, duracion) in miradas.items():
            for entrada in await cliente.search(
                track_name=strip_trailing_suffixes(titulo)
            ):
                if (
                    entrada.duration_s is not None
                    and (not length_differs(entrada.duration_s, duracion))
                    and has_lyric(entrada)
                    and title_matches(titulo, entrada.track_name)
                    and (not artist_matches(hint.artist, entrada.artist_name))
                    and usable_name(entrada.artist_name)
                ):
                    coinciden.append((entrada.artist_name.strip(), clave, titulo))
        return coinciden

    nombres: dict[str, OtherName] = {}
    for escrito, clave, titulo in await lrclib.every(de):
        otro = nombres.setdefault(normalize_text(escrito), OtherName())
        otro.escritos[escrito] += 1
        otro.titulos.setdefault(clave, titulo)
    repetidos = sorted(
        (otro for otro in nombres.values() if len(otro.titulos) >= _SE_REPITE),
        key=lambda otro: -len(otro.titulos),
    )[:_PROPUESTOS]
    log.info(
        "Looked for other names of %s in %d songs: %s",
        acotado(hint.artist),
        len(miradas),
        ", ".join(
            (f"{acotado(o.as_json()['name'])} ({len(o.titulos)})" for o in repetidos)
        )
        or "none",
    )
    return (repetidos, len(miradas))
