from __future__ import annotations
from sqlalchemy import String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, TimestampMixin, enum_column
from app.db.enums import AliasSource


class ArtistAlias(Base, TimestampMixin):
    __tablename__ = "artist_aliases"
    __table_args__ = (UniqueConstraint("artist_norm", "alias_norm"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    artist: Mapped[str] = mapped_column(String(500))
    artist_norm: Mapped[str] = mapped_column(String(500), index=True)
    alias: Mapped[str] = mapped_column(String(500))
    alias_norm: Mapped[str] = mapped_column(String(500))
    source: Mapped[AliasSource] = mapped_column(
        enum_column(AliasSource, "artist_alias_source")
    )
