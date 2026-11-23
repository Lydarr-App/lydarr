from __future__ import annotations
from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, TimestampMixin


class PlexPending(Base, TimestampMixin):
    __tablename__ = "plex_pending"
    id: Mapped[int] = mapped_column(primary_key=True)
    folder: Mapped[str] = mapped_column(String(4096))
    folder_key: Mapped[str] = mapped_column(String(4096), unique=True)

    def __repr__(self) -> str:
        return f"<PlexPending {self.folder!r}>"
