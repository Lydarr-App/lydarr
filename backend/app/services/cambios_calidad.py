from __future__ import annotations
from datetime import datetime
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.registro import get_logger
from app.db.base import utcnow
from app.db.enums import QualityChangeKind
from app.db.models import File, QualityChange, Track
from app.services.audio import AudioFile, Quality, classify_quality, is_dsd
from app.services.mundos import World, world_of

log = get_logger("QualityChanges")


async def record_same_path(session: AsyncSession, row: File, audio: AudioFile) -> bool:
    if not row.audio_hash:
        return False
    if row.audio_hash == audio.audio_hash:
        return False
    ya = await session.scalar(
        select(QualityChange.id).where(
            QualityChange.file_id == row.id,
            QualityChange.old_hash == row.audio_hash,
            QualityChange.new_hash == audio.audio_hash,
        )
    )
    if ya is not None:
        return False
    session.add(
        QualityChange(
            file_id=row.id,
            old_file_id=None,
            kind=QualityChangeKind.SAME_PATH,
            detected_at=utcnow(),
            old_hash=row.audio_hash,
            new_hash=audio.audio_hash,
            old_codec=row.codec,
            old_bitrate=row.bitrate,
            old_sample_rate=row.sample_rate,
            old_bit_depth=row.bit_depth,
            new_codec=audio.codec,
            new_bitrate=audio.bitrate,
            new_sample_rate=audio.sample_rate,
            new_bit_depth=audio.bit_depth,
        )
    )
    log.info("The audio of %s changed in place; its old quality was kept", row.path)
    return True


async def record_replaced(session: AsyncSession, old: File, new: File) -> bool:
    ya = await session.scalar(
        select(QualityChange.id).where(QualityChange.old_file_id == old.id)
    )
    if ya is not None:
        return False
    session.add(
        QualityChange(
            file_id=new.id,
            old_file_id=old.id,
            kind=QualityChangeKind.REPLACED,
            detected_at=utcnow(),
            old_hash=old.audio_hash,
            new_hash=new.audio_hash,
            old_codec=old.codec,
            old_bitrate=old.bitrate,
            old_sample_rate=old.sample_rate,
            old_bit_depth=old.bit_depth,
            new_codec=new.codec,
            new_bitrate=new.bitrate,
            new_sample_rate=new.sample_rate,
            new_bit_depth=new.bit_depth,
        )
    )
    return True


def quality_rank(
    codec: str | None,
    bit_depth: int | None,
    sample_rate: int | None,
    bitrate: int | None,
) -> tuple[int, int, int] | None:
    if is_dsd(codec):
        return (1, 0, sample_rate or 0)
    clase, _alta = classify_quality(codec, bit_depth)
    if clase is Quality.LOSSLESS:
        return (1, bit_depth or 0, sample_rate or 0)
    if clase is Quality.LOSSY:
        return (0, bitrate or 0, sample_rate or 0)
    return None


def is_upgrade(change: QualityChange) -> bool | None:
    antes = quality_rank(
        change.old_codec,
        change.old_bit_depth,
        change.old_sample_rate,
        change.old_bitrate,
    )
    despues = quality_rank(
        change.new_codec,
        change.new_bit_depth,
        change.new_sample_rate,
        change.new_bitrate,
    )
    if antes is None or despues is None:
        return None
    if is_dsd(change.old_codec) != is_dsd(change.new_codec):
        return None
    return despues > antes


def arrived_at(
    change: QualityChange, mundo: World, imported: datetime | None
) -> datetime:
    if mundo is World.LIDARR and imported is not None:
        return imported
    return change.detected_at


async def upgrade_dates(session: AsyncSession) -> list[datetime]:
    filas = await session.execute(
        select(QualityChange, File.path, File.catalog_status, Track.lidarr_date_added)
        .join(File, QualityChange.file_id == File.id)
        .outerjoin(Track, File.track_id == Track.id)
    )
    fechas = [
        arrived_at(cambio, world_of(ruta, catalogo), importado)
        for cambio, ruta, catalogo, importado in filas
        if is_upgrade(cambio)
    ]
    return sorted(fechas)
