from __future__ import annotations
from datetime import datetime
from typing import Any
from sqlalchemy import DateTime, ForeignKey, String, event, inspect, select
from sqlalchemy.orm import Mapped, Session, mapped_column
from app.db.base import Base, TimestampMixin, enum_column, utcnow
from app.db.enums import LyricsSource, LyricsStatus
from app.db.models.lyrics import Lyrics


class LyricChange(Base, TimestampMixin):
    __tablename__ = "lyric_changes"
    id: Mapped[int] = mapped_column(primary_key=True)
    lyrics_id: Mapped[int] = mapped_column(
        ForeignKey("lyrics.id", ondelete="CASCADE"), index=True
    )
    detected_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    old_status: Mapped[LyricsStatus] = mapped_column(
        enum_column(LyricsStatus, "lyric_change_old_status")
    )
    new_status: Mapped[LyricsStatus] = mapped_column(
        enum_column(LyricsStatus, "lyric_change_new_status")
    )
    old_source: Mapped[LyricsSource | None] = mapped_column(
        enum_column(LyricsSource, "lyric_change_old_source")
    )
    new_source: Mapped[LyricsSource | None] = mapped_column(
        enum_column(LyricsSource, "lyric_change_new_source")
    )
    lrclib_server: Mapped[str | None] = mapped_column(String)

    def __repr__(self) -> str:
        cambio = f"{self.old_status}->{self.new_status}"
        return f"<LyricChange lyrics_id={self.lyrics_id} {cambio}>"


def _antes(session: Session, letra: Lyrics, campo: str) -> Any:
    historia = inspect(letra).attrs[campo].history
    if historia.deleted:
        return historia.deleted[0]
    if historia.unchanged:
        return historia.unchanged[0]
    columna = getattr(Lyrics, campo)
    return session.execute(select(columna).where(Lyrics.id == letra.id)).scalar_one()


@event.listens_for(Session, "before_flush")
def _anota_cambios_de_letra(session: Session, _contexto: Any, _instancias: Any) -> None:
    for objeto in list(session.dirty):
        if not isinstance(objeto, Lyrics):
            continue
        if not inspect(objeto).attrs.status.history.has_changes():
            continue
        antes = _antes(session, objeto, "status")
        if antes == objeto.status:
            continue
        session.add(
            LyricChange(
                lyrics_id=objeto.id,
                detected_at=utcnow(),
                old_status=antes,
                new_status=objeto.status,
                old_source=_antes(session, objeto, "source"),
                new_source=objeto.source,
                lrclib_server=objeto.lrclib_server
                if objeto.source is LyricsSource.LRCLIB
                else None,
            )
        )
