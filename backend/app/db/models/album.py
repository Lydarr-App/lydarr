from __future__ import annotations
from datetime import date, datetime
from typing import TYPE_CHECKING, Any
from sqlalchemy import JSON, Date, DateTime, ForeignKey, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.artist import Artist
    from app.db.models.track import Track


class Album(Base, TimestampMixin):
    __tablename__ = "albums"
    id: Mapped[int] = mapped_column(primary_key=True)
    artist_id: Mapped[int] = mapped_column(
        ForeignKey("artists.id", ondelete="CASCADE"), index=True
    )
    lidarr_id: Mapped[int | None] = mapped_column(unique=True, index=True)
    mbid: Mapped[str | None] = mapped_column(String(36), index=True)
    release_mbid: Mapped[str | None] = mapped_column(String(36))
    title: Mapped[str] = mapped_column(String(500), index=True)
    title_norm: Mapped[str] = mapped_column(
        String(500), default="", server_default=text("('')"), index=True
    )
    release_date: Mapped[date | None] = mapped_column(Date)
    year: Mapped[int | None] = mapped_column()
    album_type: Mapped[str | None] = mapped_column(String(50))
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime)
    monitored: Mapped[bool] = mapped_column(default=False)
    path: Mapped[str | None] = mapped_column(String(1024))
    path_lower: Mapped[str | None] = mapped_column(String(1024), index=True)
    overview: Mapped[str | None] = mapped_column(Text)
    images: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    media: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    in_catalog: Mapped[bool] = mapped_column(default=True, index=True)
    artist: Mapped[Artist] = relationship(back_populates="albums")
    tracks: Mapped[list[Track]] = relationship(
        back_populates="album", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Album id={self.id} title={self.title!r}>"
