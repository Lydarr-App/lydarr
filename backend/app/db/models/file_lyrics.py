from __future__ import annotations
from datetime import datetime
from typing import TYPE_CHECKING
from sqlalchemy import JSON, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.file import File
    from app.db.models.lyrics import Lyrics


class FileLyrics(Base, TimestampMixin):
    __tablename__ = "file_lyrics"
    id: Mapped[int] = mapped_column(primary_key=True)
    file_id: Mapped[int] = mapped_column(
        ForeignKey("files.id", ondelete="CASCADE"), unique=True
    )
    lyrics_id: Mapped[int] = mapped_column(
        ForeignKey("lyrics.id", ondelete="CASCADE"), index=True
    )
    lrc_path: Mapped[str | None] = mapped_column(String(1024), unique=True)
    lrc_path_lower: Mapped[str | None] = mapped_column(String(1024), unique=True)
    pending_write: Mapped[bool] = mapped_column(default=False, index=True)
    retire_file: Mapped[bool] = mapped_column(default=False, server_default="0")
    content_hash: Mapped[str | None] = mapped_column(String(64))
    lrc_tool: Mapped[str | None] = mapped_column(String(50), index=True)
    lrc_tool_version: Mapped[str | None] = mapped_column(String(50))
    lrc_tags: Mapped[dict[str, str] | None] = mapped_column(JSON)
    duration_gap_s: Mapped[float | None] = mapped_column()
    written_at: Mapped[datetime | None] = mapped_column(DateTime)
    file: Mapped[File] = relationship(back_populates="lyrics_link")
    lyrics: Mapped[Lyrics] = relationship(back_populates="file_links")

    def __repr__(self) -> str:
        return f"<FileLyrics file_id={self.file_id} lyrics_id={self.lyrics_id}>"
