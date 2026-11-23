from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "653b34031c63"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "action_log",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(), nullable=False),
        sa.Column(
            "action",
            sa.Enum(
                "lyrics_written",
                "lyrics_replaced",
                "lrc_moved",
                "lrc_recycled",
                "sync_run",
                "scan_run",
                "reconcile_run",
                "review_resolved",
                "backup_created",
                "service_down",
                "service_recovered",
                name="action_type",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column(
            "entity_type",
            sa.Enum(
                "artist",
                "album",
                "track",
                "file",
                "lyrics",
                name="action_entity_type",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=True,
        ),
        sa.Column("entity_id", sa.Integer(), nullable=True),
        sa.Column("detail", sa.JSON(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_action_log")),
    )
    with op.batch_alter_table("action_log", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_action_log_action"), ["action"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_action_log_entity_id"), ["entity_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_action_log_occurred_at"), ["occurred_at"], unique=False
        )
    op.create_table(
        "artists",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("lidarr_id", sa.Integer(), nullable=False),
        sa.Column("mbid", sa.String(length=36), nullable=True),
        sa.Column("name", sa.String(length=500), nullable=False),
        sa.Column("path", sa.String(length=1024), nullable=True),
        sa.Column("path_lower", sa.String(length=1024), nullable=True),
        sa.Column("monitored", sa.Boolean(), nullable=False),
        sa.Column("overview", sa.Text(), nullable=True),
        sa.Column("genres", sa.JSON(), nullable=True),
        sa.Column("images", sa.JSON(), nullable=True),
        sa.Column("in_catalog", sa.Boolean(), nullable=False),
        sa.Column("last_synced_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_artists")),
        sa.UniqueConstraint("mbid", name=op.f("uq_artists_mbid")),
        sa.UniqueConstraint("path_lower", name=op.f("uq_artists_path_lower")),
    )
    with op.batch_alter_table("artists", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_artists_in_catalog"), ["in_catalog"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_artists_lidarr_id"), ["lidarr_id"], unique=True
        )
        batch_op.create_index(batch_op.f("ix_artists_name"), ["name"], unique=False)
    op.create_table(
        "history",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column(
            "entity_type",
            sa.Enum(
                "artist",
                "album",
                "track",
                "file",
                "lyrics",
                name="history_entity_type",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("reason", sa.String(length=200), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_history")),
    )
    with op.batch_alter_table("history", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_history_deleted_at"), ["deleted_at"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_history_entity_id"), ["entity_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_history_entity_type"), ["entity_type"], unique=False
        )
    op.create_table(
        "lyrics",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("artist_norm", sa.String(length=500), nullable=False),
        sa.Column("title_norm", sa.String(length=500), nullable=False),
        sa.Column("duration_s", sa.Integer(), nullable=False),
        sa.Column("artist", sa.String(length=500), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("album", sa.String(length=500), nullable=True),
        sa.Column("synced_content", sa.Text(), nullable=True),
        sa.Column("plain_content", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "synced",
                "plain",
                "instrumental",
                "possible_instrumental",
                "instrumental_confirmed",
                "not_found",
                "review",
                "medley",
                "resolved_via_work",
                "no_work",
                "work_without_lyrics",
                "work_ambiguous",
                "not_a_cover",
                name="lyrics_status",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column(
            "source",
            sa.Enum(
                "lrclib",
                "manual",
                "manual_external",
                "import",
                name="lyrics_source",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=True,
        ),
        sa.Column("lrclib_id", sa.Integer(), nullable=True),
        sa.Column("original_artist", sa.String(length=500), nullable=True),
        sa.Column("checked_at", sa.DateTime(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_lyrics")),
        sa.UniqueConstraint(
            "artist_norm", "title_norm", "duration_s", name="lyrics_identity"
        ),
    )
    with op.batch_alter_table("lyrics", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_lyrics_checked_at"), ["checked_at"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_lyrics_lrclib_id"), ["lrclib_id"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_lyrics_status"), ["status"], unique=False)
    op.create_table(
        "tasks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("interval_seconds", sa.Integer(), nullable=True),
        sa.Column("cron", sa.String(length=100), nullable=True),
        sa.Column("last_run_at", sa.DateTime(), nullable=True),
        sa.Column("last_finished_at", sa.DateTime(), nullable=True),
        sa.Column(
            "last_status",
            sa.Enum(
                "running",
                "complete",
                "incomplete",
                "aborted",
                "failed",
                name="task_run_status",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=True,
        ),
        sa.Column("last_message", sa.Text(), nullable=True),
        sa.Column("next_run_at", sa.DateTime(), nullable=True),
        sa.Column("running", sa.Boolean(), nullable=False),
        sa.Column("locked_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tasks")),
        sa.UniqueConstraint("name", name=op.f("uq_tasks_name")),
    )
    with op.batch_alter_table("tasks", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_tasks_next_run_at"), ["next_run_at"], unique=False
        )
    op.create_table(
        "albums",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("artist_id", sa.Integer(), nullable=False),
        sa.Column("lidarr_id", sa.Integer(), nullable=False),
        sa.Column("mbid", sa.String(length=36), nullable=True),
        sa.Column("release_mbid", sa.String(length=36), nullable=True),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("release_date", sa.Date(), nullable=True),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("album_type", sa.String(length=50), nullable=True),
        sa.Column("monitored", sa.Boolean(), nullable=False),
        sa.Column("path", sa.String(length=1024), nullable=True),
        sa.Column("path_lower", sa.String(length=1024), nullable=True),
        sa.Column("overview", sa.Text(), nullable=True),
        sa.Column("images", sa.JSON(), nullable=True),
        sa.Column("in_catalog", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["artist_id"],
            ["artists.id"],
            name=op.f("fk_albums_artist_id_artists"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_albums")),
        sa.UniqueConstraint("path_lower", name=op.f("uq_albums_path_lower")),
    )
    with op.batch_alter_table("albums", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_albums_artist_id"), ["artist_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_albums_in_catalog"), ["in_catalog"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_albums_lidarr_id"), ["lidarr_id"], unique=True
        )
        batch_op.create_index(batch_op.f("ix_albums_mbid"), ["mbid"], unique=False)
        batch_op.create_index(batch_op.f("ix_albums_title"), ["title"], unique=False)
    op.create_table(
        "tracks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("album_id", sa.Integer(), nullable=False),
        sa.Column("lidarr_id", sa.Integer(), nullable=False),
        sa.Column("recording_mbid", sa.String(length=36), nullable=True),
        sa.Column("track_mbid", sa.String(length=36), nullable=True),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("track_number", sa.String(length=10), nullable=True),
        sa.Column("medium_number", sa.Integer(), nullable=False),
        sa.Column("catalog_duration_ms", sa.Integer(), nullable=True),
        sa.Column("has_file", sa.Boolean(), nullable=False),
        sa.Column("lidarr_trackfile_id", sa.Integer(), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "with_file",
                "pending",
                "inconsistent",
                name="track_status",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("in_catalog", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["album_id"],
            ["albums.id"],
            name=op.f("fk_tracks_album_id_albums"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tracks")),
    )
    with op.batch_alter_table("tracks", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_tracks_album_id"), ["album_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_tracks_in_catalog"), ["in_catalog"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_tracks_lidarr_id"), ["lidarr_id"], unique=True
        )
        batch_op.create_index(
            batch_op.f("ix_tracks_lidarr_trackfile_id"),
            ["lidarr_trackfile_id"],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f("ix_tracks_recording_mbid"), ["recording_mbid"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_tracks_status"), ["status"], unique=False)
        batch_op.create_index(batch_op.f("ix_tracks_title"), ["title"], unique=False)
    op.create_table(
        "files",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("track_id", sa.Integer(), nullable=True),
        sa.Column("lidarr_trackfile_id", sa.Integer(), nullable=True),
        sa.Column("path", sa.String(length=1024), nullable=False),
        sa.Column("path_lower", sa.String(length=1024), nullable=False),
        sa.Column("audio_hash", sa.String(length=32), nullable=True),
        sa.Column("hashed_at", sa.DateTime(), nullable=True),
        sa.Column("size", sa.Integer(), nullable=True),
        sa.Column("mtime", sa.Float(), nullable=True),
        sa.Column("extension", sa.String(length=16), nullable=True),
        sa.Column("codec", sa.String(length=32), nullable=True),
        sa.Column("bitrate", sa.Integer(), nullable=True),
        sa.Column("sample_rate", sa.Integer(), nullable=True),
        sa.Column("channels", sa.Integer(), nullable=True),
        sa.Column("duration_s", sa.Float(), nullable=True),
        sa.Column("duration_suspect", sa.Boolean(), nullable=False),
        sa.Column("tag_title", sa.String(length=500), nullable=True),
        sa.Column("tag_artist", sa.String(length=500), nullable=True),
        sa.Column("tag_album", sa.String(length=500), nullable=True),
        sa.Column("tag_album_artist", sa.String(length=500), nullable=True),
        sa.Column("tag_recording_mbid", sa.String(length=36), nullable=True),
        sa.Column("tag_track_mbid", sa.String(length=36), nullable=True),
        sa.Column("tag_album_mbid", sa.String(length=36), nullable=True),
        sa.Column("has_embedded_lyrics", sa.Boolean(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "present",
                "read_error",
                "missing",
                "replaced",
                "moved",
                name="file_status",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column(
            "catalog_status",
            sa.Enum(
                "cataloged",
                "uncataloged",
                name="catalog_status",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("replaced_by_id", sa.Integer(), nullable=True),
        sa.Column("read_error", sa.Text(), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["replaced_by_id"],
            ["files.id"],
            name=op.f("fk_files_replaced_by_id_files"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["track_id"],
            ["tracks.id"],
            name=op.f("fk_files_track_id_tracks"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_files")),
        sa.UniqueConstraint(
            "lidarr_trackfile_id", name=op.f("uq_files_lidarr_trackfile_id")
        ),
        sa.UniqueConstraint("path", name=op.f("uq_files_path")),
    )
    with op.batch_alter_table("files", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_files_audio_hash"), ["audio_hash"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_files_catalog_status"), ["catalog_status"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_files_path_lower"), ["path_lower"], unique=True
        )
        batch_op.create_index(batch_op.f("ix_files_status"), ["status"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_files_track_id"), ["track_id"], unique=False
        )
    op.create_table(
        "file_lyrics",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("file_id", sa.Integer(), nullable=False),
        sa.Column("lyrics_id", sa.Integer(), nullable=False),
        sa.Column("lrc_path", sa.String(length=1024), nullable=True),
        sa.Column("lrc_path_lower", sa.String(length=1024), nullable=True),
        sa.Column("pending_write", sa.Boolean(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=True),
        sa.Column("written_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["file_id"],
            ["files.id"],
            name=op.f("fk_file_lyrics_file_id_files"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["lyrics_id"],
            ["lyrics.id"],
            name=op.f("fk_file_lyrics_lyrics_id_lyrics"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_file_lyrics")),
        sa.UniqueConstraint("file_id", name=op.f("uq_file_lyrics_file_id")),
        sa.UniqueConstraint("lrc_path", name=op.f("uq_file_lyrics_lrc_path")),
        sa.UniqueConstraint(
            "lrc_path_lower", name=op.f("uq_file_lyrics_lrc_path_lower")
        ),
    )
    with op.batch_alter_table("file_lyrics", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_file_lyrics_lyrics_id"), ["lyrics_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_file_lyrics_pending_write"), ["pending_write"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("file_lyrics", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_file_lyrics_pending_write"))
        batch_op.drop_index(batch_op.f("ix_file_lyrics_lyrics_id"))
    op.drop_table("file_lyrics")
    with op.batch_alter_table("files", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_files_track_id"))
        batch_op.drop_index(batch_op.f("ix_files_status"))
        batch_op.drop_index(batch_op.f("ix_files_path_lower"))
        batch_op.drop_index(batch_op.f("ix_files_catalog_status"))
        batch_op.drop_index(batch_op.f("ix_files_audio_hash"))
    op.drop_table("files")
    with op.batch_alter_table("tracks", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_tracks_title"))
        batch_op.drop_index(batch_op.f("ix_tracks_status"))
        batch_op.drop_index(batch_op.f("ix_tracks_recording_mbid"))
        batch_op.drop_index(batch_op.f("ix_tracks_lidarr_trackfile_id"))
        batch_op.drop_index(batch_op.f("ix_tracks_lidarr_id"))
        batch_op.drop_index(batch_op.f("ix_tracks_in_catalog"))
        batch_op.drop_index(batch_op.f("ix_tracks_album_id"))
    op.drop_table("tracks")
    with op.batch_alter_table("albums", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_albums_title"))
        batch_op.drop_index(batch_op.f("ix_albums_mbid"))
        batch_op.drop_index(batch_op.f("ix_albums_lidarr_id"))
        batch_op.drop_index(batch_op.f("ix_albums_in_catalog"))
        batch_op.drop_index(batch_op.f("ix_albums_artist_id"))
    op.drop_table("albums")
    with op.batch_alter_table("tasks", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_tasks_next_run_at"))
    op.drop_table("tasks")
    with op.batch_alter_table("lyrics", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_lyrics_status"))
        batch_op.drop_index(batch_op.f("ix_lyrics_lrclib_id"))
        batch_op.drop_index(batch_op.f("ix_lyrics_checked_at"))
    op.drop_table("lyrics")
    with op.batch_alter_table("history", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_history_entity_type"))
        batch_op.drop_index(batch_op.f("ix_history_entity_id"))
        batch_op.drop_index(batch_op.f("ix_history_deleted_at"))
    op.drop_table("history")
    with op.batch_alter_table("artists", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_artists_name"))
        batch_op.drop_index(batch_op.f("ix_artists_lidarr_id"))
        batch_op.drop_index(batch_op.f("ix_artists_in_catalog"))
    op.drop_table("artists")
    with op.batch_alter_table("action_log", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_action_log_occurred_at"))
        batch_op.drop_index(batch_op.f("ix_action_log_entity_id"))
        batch_op.drop_index(batch_op.f("ix_action_log_action"))
    op.drop_table("action_log")
