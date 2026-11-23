from __future__ import annotations
from datetime import datetime
from typing import Any
from sqlalchemy import JSON, DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, TimestampMixin, enum_column
from app.db.enums import WebhookMode, WebhookOutcome


class WebhookRun(Base, TimestampMixin):
    __tablename__ = "webhook_runs"
    __table_args__ = (Index("ix_webhook_runs_processed_at", "processed_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    received_at: Mapped[datetime] = mapped_column(DateTime)
    processed_at: Mapped[datetime] = mapped_column(DateTime)
    mode: Mapped[WebhookMode] = mapped_column(enum_column(WebhookMode, "webhook_mode"))
    outcome: Mapped[WebhookOutcome] = mapped_column(
        enum_column(WebhookOutcome, "webhook_outcome")
    )
    artist_name: Mapped[str | None] = mapped_column(String(300))
    lidarr_id: Mapped[int | None] = mapped_column(Integer)
    mbid: Mapped[str | None] = mapped_column(String(64))
    events: Mapped[dict[str, Any]] = mapped_column(JSON)
    artists: Mapped[int] = mapped_column(Integer, default=1)
    lyrics_found: Mapped[int] = mapped_column(Integer, default=0)
    detail: Mapped[str | None] = mapped_column(String(500))

    def __repr__(self) -> str:
        return f"<WebhookRun {self.mode} {self.outcome} {self.artist_name!r}>"
