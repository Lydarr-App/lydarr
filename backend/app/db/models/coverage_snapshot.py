from __future__ import annotations
from datetime import date
from sqlalchemy import Date, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, TimestampMixin


class CoverageSnapshot(Base, TimestampMixin):
    __tablename__ = "coverage_snapshots"
    __table_args__ = (
        UniqueConstraint("captured_on", "artist_id", name="coverage_snapshot_day"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    captured_on: Mapped[date] = mapped_column(Date, index=True)
    artist_id: Mapped[int | None] = mapped_column(
        ForeignKey("artists.id", ondelete="CASCADE"), index=True
    )
    files_total: Mapped[int] = mapped_column(default=0)
    lyrics_synced: Mapped[int] = mapped_column(default=0)
    lyrics_plain: Mapped[int] = mapped_column(default=0)
    lyrics_instrumental: Mapped[int] = mapped_column(default=0)
    lyrics_missing: Mapped[int] = mapped_column(default=0)
    lyrics_expected_on_disk: Mapped[int] = mapped_column(default=0, server_default="0")
    lyrics_written: Mapped[int] = mapped_column(default=0, server_default="0")
    catalog_tracks_total: Mapped[int] = mapped_column(default=0)
    catalog_tracks_with_file: Mapped[int] = mapped_column(default=0)
    files_lossless: Mapped[int | None] = mapped_column(default=None)
    files_lossy: Mapped[int | None] = mapped_column(default=None)
    files_unknown: Mapped[int | None] = mapped_column(default=None)
    files_hi_res: Mapped[int | None] = mapped_column(default=None)
    files_depth_unknown: Mapped[int | None] = mapped_column(default=None)
    lyrics_never_searched: Mapped[int | None] = mapped_column(default=None)
    artists_total: Mapped[int | None] = mapped_column(default=None)
    albums_total: Mapped[int | None] = mapped_column(default=None)
    files_uncataloged: Mapped[int | None] = mapped_column(default=None)
    files_own: Mapped[int | None] = mapped_column(default=None)
    files_loose: Mapped[int | None] = mapped_column(default=None)
    lyrics_invalid: Mapped[int | None] = mapped_column(default=None)

    def __repr__(self) -> str:
        return f"<CoverageSnapshot {self.captured_on} artist_id={self.artist_id}>"
