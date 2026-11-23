from __future__ import annotations
from datetime import datetime
from typing import TYPE_CHECKING, Any
from sqlalchemy import (
    JSON,
    ColumnElement,
    DateTime,
    String,
    Text,
    UniqueConstraint,
    or_,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates
from app.db.base import Base, TimestampMixin, enum_column
from app.db.enums import (
    NEEDS_REVIEW_STATUSES,
    LyricsSource,
    LyricsStatus,
    VersionDoubt,
    needs_decision,
)

if TYPE_CHECKING:
    from app.db.models.file_lyrics import FileLyrics


class Lyrics(Base, TimestampMixin):
    __tablename__ = "lyrics"
    __table_args__ = (
        UniqueConstraint(
            "artist_norm", "title_norm", "duration_s", name="lyrics_identity"
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    artist_norm: Mapped[str] = mapped_column(String(500))
    title_norm: Mapped[str] = mapped_column(String(500))
    duration_s: Mapped[int] = mapped_column()
    artist: Mapped[str] = mapped_column(String(500))
    title: Mapped[str] = mapped_column(String(500))
    album: Mapped[str | None] = mapped_column(String(500))
    synced_content: Mapped[str | None] = mapped_column(Text)
    plain_content: Mapped[str | None] = mapped_column(Text)
    status: Mapped[LyricsStatus] = mapped_column(
        enum_column(LyricsStatus, "lyrics_status"), index=True
    )
    source: Mapped[LyricsSource | None] = mapped_column(
        enum_column(LyricsSource, "lyrics_source")
    )
    lrclib_id: Mapped[int | None] = mapped_column(index=True)
    lrclib_server: Mapped[str | None] = mapped_column()
    rejected_lrclib_ids: Mapped[list[int] | None] = mapped_column(JSON)
    lrclib_duration_s: Mapped[float | None] = mapped_column()
    synced_offer: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    synced_offer_declined_at: Mapped[datetime | None] = mapped_column(DateTime)
    provenance_doubt: Mapped[list[str] | None] = mapped_column(JSON(none_as_null=True))
    version_doubt: Mapped[VersionDoubt | None] = mapped_column(
        enum_column(VersionDoubt, "version_doubt")
    )
    original_artist: Mapped[str | None] = mapped_column(String(500))
    checked_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    attempts: Mapped[int] = mapped_column(default=0)
    match_trace: Mapped[list[dict[str, str]] | None] = mapped_column(JSON)
    file_links: Mapped[list[FileLyrics]] = relationship(back_populates="lyrics")

    @validates("source")
    def _sin_servidor_ajeno(self, _clave: str, fuente: LyricsSource | None) -> Any:
        if fuente is not None and fuente is not LyricsSource.LRCLIB:
            self.lrclib_server = None
        if fuente is not LyricsSource.MANUAL:
            self.provenance_doubt = None
        return fuente

    @property
    def awaits_decision(self) -> bool:
        return needs_decision(
            self.status,
            self.version_doubt,
            self.synced_offer is not None,
            self.provenance_doubt is not None,
        )

    def __repr__(self) -> str:
        return f"<Lyrics id={self.id} artist={self.artist!r} title={self.title!r}>"


def awaiting_decision() -> ColumnElement[bool]:
    return or_(
        Lyrics.status.in_(NEEDS_REVIEW_STATUSES),
        Lyrics.version_doubt.is_not(None),
        Lyrics.synced_offer.is_not(None),
        Lyrics.provenance_doubt.is_not(None),
    )
