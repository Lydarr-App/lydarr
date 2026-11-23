from __future__ import annotations
from datetime import datetime
from typing import Any
from sqlalchemy import JSON, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, enum_column, utcnow
from app.db.enums import EntityType


class History(Base):
    __tablename__ = "history"
    id: Mapped[int] = mapped_column(primary_key=True)
    entity_type: Mapped[EntityType] = mapped_column(
        enum_column(EntityType, "history_entity_type"), index=True
    )
    entity_id: Mapped[int] = mapped_column(index=True)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON)
    reason: Mapped[str | None] = mapped_column(String(200))
    deleted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    def __repr__(self) -> str:
        return f"<History {self.entity_type}={self.entity_id}>"
