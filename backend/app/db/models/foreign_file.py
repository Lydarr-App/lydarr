from __future__ import annotations
from datetime import datetime
from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, utcnow


class ForeignFile(Base):
    __tablename__ = "foreign_files"
    id: Mapped[int] = mapped_column(primary_key=True)
    path: Mapped[str] = mapped_column(String(1024), unique=True)
    path_lower: Mapped[str] = mapped_column(String(1024), unique=True)
    folder_lower: Mapped[str] = mapped_column(String(1024), index=True)
    extension: Mapped[str] = mapped_column(String(32))
    size: Mapped[int | None] = mapped_column(Integer)
    detected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    def __repr__(self) -> str:
        return f"<ForeignFile {self.path}>"
