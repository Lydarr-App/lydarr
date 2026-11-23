from __future__ import annotations
from datetime import datetime
from typing import Any
from sqlalchemy import JSON, DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, TimestampMixin, enum_column
from app.db.enums import MessageLevel


class Message(Base, TimestampMixin):
    __tablename__ = "messages"
    __table_args__ = (Index("uq_messages_key", "key", unique=True),)
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(100))
    level: Mapped[MessageLevel] = mapped_column(
        enum_column(MessageLevel, "message_level"), index=True
    )
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    read_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    occurrences: Mapped[int] = mapped_column(Integer, default=1, server_default="1")

    def __repr__(self) -> str:
        return f"<Message key={self.key!r} level={self.level}>"
