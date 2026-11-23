from __future__ import annotations
from datetime import datetime
from typing import Any
from sqlalchemy import JSON, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, enum_column, utcnow
from app.db.enums import ActionType, EntityType


class ActionLog(Base):
    __tablename__ = "action_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    action: Mapped[ActionType] = mapped_column(
        enum_column(ActionType, "action_type"), index=True
    )
    entity_type: Mapped[EntityType | None] = mapped_column(
        enum_column(EntityType, "action_entity_type")
    )
    entity_id: Mapped[int | None] = mapped_column(index=True)
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    def __repr__(self) -> str:
        return f"<ActionLog {self.action} at={self.occurred_at}>"
