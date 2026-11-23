from __future__ import annotations
from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, TimestampMixin, enum_column
from app.db.enums import QualityChangeKind


class QualityChange(Base, TimestampMixin):
    __tablename__ = "quality_changes"
    __table_args__ = (
        UniqueConstraint("old_file_id", name="quality_change_old_file"),
        Index(
            "quality_change_same_path",
            "file_id",
            "old_hash",
            "new_hash",
            unique=True,
            sqlite_where=text("old_file_id IS NULL"),
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    file_id: Mapped[int] = mapped_column(
        ForeignKey("files.id", ondelete="CASCADE"), index=True
    )
    old_file_id: Mapped[int | None] = mapped_column(
        ForeignKey("files.id", ondelete="SET NULL")
    )
    kind: Mapped[QualityChangeKind] = mapped_column(
        enum_column(QualityChangeKind, "quality_change_kind")
    )
    detected_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    old_hash: Mapped[str | None] = mapped_column(String(32))
    new_hash: Mapped[str | None] = mapped_column(String(32))
    old_codec: Mapped[str | None] = mapped_column(String(32))
    old_bitrate: Mapped[int | None] = mapped_column()
    old_sample_rate: Mapped[int | None] = mapped_column()
    old_bit_depth: Mapped[int | None] = mapped_column()
    new_codec: Mapped[str | None] = mapped_column(String(32))
    new_bitrate: Mapped[int | None] = mapped_column()
    new_sample_rate: Mapped[int | None] = mapped_column()
    new_bit_depth: Mapped[int | None] = mapped_column()

    def __repr__(self) -> str:
        return f"<QualityChange file_id={self.file_id} {self.kind}>"
