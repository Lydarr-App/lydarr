from __future__ import annotations
from datetime import datetime
from typing import TYPE_CHECKING
from sqlalchemy import Boolean, DateTime, ForeignKey, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, TimestampMixin, enum_column
from app.db.enums import TrackStatus

if TYPE_CHECKING:
    from app.db.models.album import Album
    from app.db.models.file import File


class Track(Base, TimestampMixin):
    __tablename__ = "tracks"
    id: Mapped[int] = mapped_column(primary_key=True)
    album_id: Mapped[int] = mapped_column(
        ForeignKey("albums.id", ondelete="CASCADE"), index=True
    )
    lidarr_id: Mapped[int | None] = mapped_column(unique=True, index=True)
    recording_mbid: Mapped[str | None] = mapped_column(String(36), index=True)
    track_mbid: Mapped[str | None] = mapped_column(String(36))
    title: Mapped[str] = mapped_column(String(500), index=True)
    title_norm: Mapped[str] = mapped_column(
        String(500), default="", server_default=text("('')"), index=True
    )
    track_number: Mapped[str | None] = mapped_column(String(10))
    medium_number: Mapped[int] = mapped_column(default=1)
    catalog_duration_ms: Mapped[int | None] = mapped_column()
    has_file: Mapped[bool] = mapped_column(default=False)
    lidarr_trackfile_id: Mapped[int | None] = mapped_column(index=True)
    lidarr_file_path: Mapped[str | None] = mapped_column(String(1024))
    lidarr_file_path_lower: Mapped[str | None] = mapped_column(String(1024), index=True)
    lidarr_date_added: Mapped[datetime | None] = mapped_column(DateTime)
    lidarr_cutoff_unmet: Mapped[bool | None] = mapped_column(Boolean)
    status: Mapped[TrackStatus] = mapped_column(
        enum_column(TrackStatus, "track_status"),
        default=TrackStatus.PENDING,
        index=True,
    )
    in_catalog: Mapped[bool] = mapped_column(default=True, index=True)
    album: Mapped[Album] = relationship(back_populates="tracks")
    files: Mapped[list[File]] = relationship(back_populates="track")

    def __repr__(self) -> str:
        return f"<Track id={self.id} title={self.title!r}>"
