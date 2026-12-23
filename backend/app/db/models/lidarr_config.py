from __future__ import annotations
from datetime import datetime
from sqlalchemy import JSON, Boolean, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, TimestampMixin, enum_column, utcnow
from app.db.enums import WriteAudioTags


class LidarrConfig(Base, TimestampMixin):
    __tablename__ = "lidarr_config"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    recycle_bin: Mapped[str | None] = mapped_column(String(1024))
    recycle_bin_source: Mapped[str | None] = mapped_column(String(1024))
    recycle_bin_cleanup_days: Mapped[int | None]
    delete_empty_folders: Mapped[bool] = mapped_column(Boolean, default=False)
    import_extra_files: Mapped[bool] = mapped_column(Boolean, default=False)
    extra_file_extensions: Mapped[str | None] = mapped_column(String(500))
    write_audio_tags: Mapped[WriteAudioTags | None] = mapped_column(
        enum_column(WriteAudioTags, "write_audio_tags")
    )
    scrub_audio_tags: Mapped[bool | None] = mapped_column(Boolean)
    rename_tracks: Mapped[bool] = mapped_column(Boolean, default=False)
    replace_illegal_characters: Mapped[bool] = mapped_column(Boolean, default=False)
    colon_replacement_format: Mapped[int | None]
    artist_folder_format: Mapped[str | None] = mapped_column(String(500))
    standard_track_format: Mapped[str | None] = mapped_column(String(500))
    multi_disc_track_format: Mapped[str | None] = mapped_column(String(500))
    metadata_writers: Mapped[dict[str, dict[str, bool]] | None] = mapped_column(
        JSON(none_as_null=True)
    )
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    def __repr__(self) -> str:
        return f"<LidarrConfig fetched_at={self.fetched_at!r}>"
