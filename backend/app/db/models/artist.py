from __future__ import annotations
from datetime import datetime
from typing import TYPE_CHECKING, Any
from sqlalchemy import JSON, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.album import Album


class Artist(Base, TimestampMixin):
    __tablename__ = "artists"
    id: Mapped[int] = mapped_column(primary_key=True)
    lidarr_id: Mapped[int | None] = mapped_column(unique=True, index=True)
    mbid: Mapped[str | None] = mapped_column(String(36), unique=True)
    name: Mapped[str] = mapped_column(String(500), index=True)
    sort_name: Mapped[str | None] = mapped_column(String(500), index=True)
    path: Mapped[str | None] = mapped_column(String(1024))
    path_lower: Mapped[str | None] = mapped_column(String(1024), unique=True)
    root_folder_id: Mapped[int | None] = mapped_column(
        ForeignKey("lidarr_root_folders.id", ondelete="SET NULL"), index=True
    )
    monitored: Mapped[bool] = mapped_column(default=False)
    overview: Mapped[str | None] = mapped_column(Text)
    genres: Mapped[list[str] | None] = mapped_column(JSON)
    images: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    in_catalog: Mapped[bool] = mapped_column(default=True, index=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime)
    missing_since: Mapped[datetime | None] = mapped_column(DateTime)
    albums: Mapped[list[Album]] = relationship(
        back_populates="artist", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Artist id={self.id} name={self.name!r}>"
