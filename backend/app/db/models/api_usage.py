from __future__ import annotations
from datetime import date
from sqlalchemy import Date, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, TimestampMixin


class ApiUsage(Base, TimestampMixin):
    __tablename__ = "api_usage"
    __table_args__ = (
        UniqueConstraint("day", "api", "endpoint", name="api_usage_daily"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    api: Mapped[str] = mapped_column(String(20), index=True)
    endpoint: Mapped[str] = mapped_column(String(100))
    requests: Mapped[int] = mapped_column(default=0)
    served_local: Mapped[int] = mapped_column(default=0)
    forwarded: Mapped[int] = mapped_column(default=0)
    errors: Mapped[int] = mapped_column(default=0)
    rejected: Mapped[int] = mapped_column(default=0, server_default="0")

    def __repr__(self) -> str:
        return f"<ApiUsage {self.day} {self.api}{self.endpoint}>"
