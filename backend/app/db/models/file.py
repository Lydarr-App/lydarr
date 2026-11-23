from __future__ import annotations
from datetime import datetime
from typing import TYPE_CHECKING
from sqlalchemy import JSON, DateTime, ForeignKey, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, TimestampMixin, enum_column
from app.db.enums import CatalogStatus, FileStatus

if TYPE_CHECKING:
    from app.db.models.file_lyrics import FileLyrics
    from app.db.models.track import Track


class File(Base, TimestampMixin):
    __tablename__ = "files"
    id: Mapped[int] = mapped_column(primary_key=True)
    track_id: Mapped[int | None] = mapped_column(
        ForeignKey("tracks.id", ondelete="SET NULL"), index=True
    )
    lidarr_trackfile_id: Mapped[int | None] = mapped_column(unique=True)
    path: Mapped[str] = mapped_column(String(1024), unique=True)
    path_lower: Mapped[str] = mapped_column(String(1024), unique=True, index=True)
    audio_hash: Mapped[str | None] = mapped_column(String(32), index=True)
    hashed_at: Mapped[datetime | None] = mapped_column(DateTime)
    size: Mapped[int | None] = mapped_column()
    mtime: Mapped[float | None] = mapped_column()
    extension: Mapped[str | None] = mapped_column(String(16))
    codec: Mapped[str | None] = mapped_column(String(32))
    bitrate: Mapped[int | None] = mapped_column()
    sample_rate: Mapped[int | None] = mapped_column()
    channels: Mapped[int | None] = mapped_column()
    bit_depth: Mapped[int | None] = mapped_column()
    duration_s: Mapped[float | None] = mapped_column()
    duration_suspect: Mapped[bool] = mapped_column(default=False)
    tag_title: Mapped[str | None] = mapped_column(String(500))
    tag_artist: Mapped[str | None] = mapped_column(String(500))
    tag_search: Mapped[str] = mapped_column(
        String(1000), default="", server_default=text("('')"), index=True
    )
    tag_album: Mapped[str | None] = mapped_column(String(500))
    tag_year: Mapped[int | None] = mapped_column()
    tag_year_read: Mapped[bool] = mapped_column(default=False, server_default="0")
    tag_album_artist: Mapped[str | None] = mapped_column(String(500))
    tag_recording_mbid: Mapped[str | None] = mapped_column(String(36))
    tag_track_mbid: Mapped[str | None] = mapped_column(String(36))
    tag_album_mbid: Mapped[str | None] = mapped_column(String(36))
    has_embedded_lyrics: Mapped[bool] = mapped_column(default=False)
    embedded_lyrics_junk: Mapped[bool] = mapped_column(
        default=False, server_default="0"
    )
    embedded_lyrics_applied: Mapped[str | None] = mapped_column(String(64))
    has_embedded_cover: Mapped[bool | None] = mapped_column(default=None)
    has_lrc: Mapped[bool] = mapped_column(default=False, index=True)
    lrc_synced: Mapped[bool | None] = mapped_column()
    lrc_valid: Mapped[bool | None] = mapped_column()
    lrc_accepted_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    lrc_accepted_fingerprint: Mapped[str | None] = mapped_column(String(64))
    lrc_issues: Mapped[list[str] | None] = mapped_column(JSON)
    foreign_txt_fingerprint: Mapped[str | None] = mapped_column(String(64))
    foreign_txt_kept: Mapped[str | None] = mapped_column(String(64))
    capture_rejected: Mapped[list[str] | None] = mapped_column(JSON(none_as_null=True))
    status: Mapped[FileStatus] = mapped_column(
        enum_column(FileStatus, "file_status"), default=FileStatus.PRESENT, index=True
    )
    catalog_status: Mapped[CatalogStatus] = mapped_column(
        enum_column(CatalogStatus, "catalog_status"),
        default=CatalogStatus.UNCATALOGED,
        index=True,
    )
    missing_scans: Mapped[int] = mapped_column(default=0, server_default="0")
    replaced_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("files.id", ondelete="SET NULL")
    )
    lost_track_id: Mapped[int | None] = mapped_column()
    read_error: Mapped[str | None] = mapped_column(Text)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime)
    track: Mapped[Track | None] = relationship(back_populates="files")
    replaced_by: Mapped[File | None] = relationship(remote_side=[id])
    lyrics_link: Mapped[FileLyrics | None] = relationship(
        back_populates="file", cascade="all, delete-orphan", uselist=False
    )

    def __repr__(self) -> str:
        return f"<File id={self.id} path={self.path!r}>"
