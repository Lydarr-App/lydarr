from __future__ import annotations
from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, enum_column, utcnow
from app.db.enums import DiscardReason


class DiscardedFile(Base):
    __tablename__ = "discarded_files"
    id: Mapped[int] = mapped_column(primary_key=True)
    origin_path: Mapped[str] = mapped_column(String(1024), index=True)
    discarded_path: Mapped[str] = mapped_column(String(1024), unique=True)
    discarded_path_lower: Mapped[str] = mapped_column(String(1024), unique=True)
    discarded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    file_id: Mapped[int | None] = mapped_column(
        ForeignKey("files.id", ondelete="SET NULL")
    )
    size: Mapped[int | None] = mapped_column()
    reason: Mapped[DiscardReason | None] = mapped_column(
        enum_column(DiscardReason, "discard_reason")
    )

    def __repr__(self) -> str:
        return f"<DiscardedFile {self.discarded_path}>"
