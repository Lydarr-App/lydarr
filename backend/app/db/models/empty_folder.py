from __future__ import annotations
from datetime import datetime
from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, utcnow


class EmptyFolder(Base):
    __tablename__ = "empty_folders"
    id: Mapped[int] = mapped_column(primary_key=True)
    path: Mapped[str] = mapped_column(String(1024), unique=True)
    path_lower: Mapped[str] = mapped_column(String(1024), unique=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    def __repr__(self) -> str:
        return f"<EmptyFolder {self.path}>"
