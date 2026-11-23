from __future__ import annotations
from datetime import datetime
from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, TimestampMixin, utcnow


class LidarrRootFolder(Base, TimestampMixin):
    __tablename__ = "lidarr_root_folders"
    id: Mapped[int] = mapped_column(primary_key=True)
    lidarr_id: Mapped[int] = mapped_column(unique=True)
    name: Mapped[str] = mapped_column(String(255))
    path: Mapped[str | None] = mapped_column(String(1024), unique=True)
    path_lower: Mapped[str | None] = mapped_column(
        String(1024), unique=True, index=True
    )
    source_path: Mapped[str] = mapped_column(String(1024))
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    def __repr__(self) -> str:
        return f"<LidarrRootFolder path={self.path!r}>"
