from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.enums import FileStatus, LyricsStatus, coverage_bucket
from app.db.models import File, FileLyrics, LyricChange, Lyrics
from app.services.mundos import World, world_of

_ESCALON = {"none": 0, "plain": 1, "synced": 2}


def lyric_step(old: LyricsStatus, new: LyricsStatus) -> str | None:
    antes = _ESCALON.get(coverage_bucket(old))
    despues = _ESCALON.get(coverage_bucket(new))
    if antes is None or despues is None or antes == despues:
        return None
    if despues > antes:
        return "found" if antes == 0 else "synced"
    return "lost" if despues == 0 else "unsynced"


UP_STEPS = frozenset({"found", "synced"})
_PARES = [
    (antes, despues)
    for antes in LyricsStatus
    for despues in LyricsStatus
    if lyric_step(antes, despues) is not None
]


@dataclass
class LyricStep:
    change: LyricChange
    step: str
    title: str
    artist: str
    tracks: int = 0

    @property
    def up(self) -> bool:
        return self.step in UP_STEPS


async def lyric_steps(
    session: AsyncSession, *, since: datetime | None = None
) -> list[LyricStep]:
    consulta = (
        select(LyricChange, Lyrics.title, Lyrics.artist, File.path, File.catalog_status)
        .join(Lyrics, LyricChange.lyrics_id == Lyrics.id)
        .join(FileLyrics, FileLyrics.lyrics_id == LyricChange.lyrics_id)
        .join(File, FileLyrics.file_id == File.id)
        .where(
            File.status == FileStatus.PRESENT,
            tuple_(LyricChange.old_status, LyricChange.new_status).in_(_PARES),
        )
    )
    if since is not None:
        consulta = consulta.where(LyricChange.detected_at >= since)
    por_cambio: dict[int, LyricStep] = {}
    for cambio, titulo, artista, ruta, catalogo in await session.execute(consulta):
        paso = lyric_step(cambio.old_status, cambio.new_status)
        if paso is None or world_of(ruta, catalogo) is World.LOOSE:
            continue
        por_cambio.setdefault(
            cambio.id, LyricStep(cambio, paso, title=titulo, artist=artista)
        ).tracks += 1
    return sorted(
        por_cambio.values(),
        key=lambda p: (p.change.detected_at, p.change.id),
        reverse=True,
    )


async def lyric_upgrade_dates(session: AsyncSession) -> list[datetime]:
    fechas = [
        paso.change.detected_at
        for paso in await lyric_steps(session)
        if paso.up
        for _archivo in range(paso.tracks)
    ]
    return sorted(fechas)
