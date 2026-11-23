from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "372c253a2f51"
down_revision: str | Sequence[str] | None = "e6b2f4a91c37"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "lidarr_config",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("recycle_bin", sa.String(length=1024), nullable=True),
        sa.Column("recycle_bin_source", sa.String(length=1024), nullable=True),
        sa.Column("recycle_bin_cleanup_days", sa.Integer(), nullable=True),
        sa.Column("delete_empty_folders", sa.Boolean(), nullable=False),
        sa.Column("import_extra_files", sa.Boolean(), nullable=False),
        sa.Column("extra_file_extensions", sa.String(length=500), nullable=True),
        sa.Column(
            "write_audio_tags",
            sa.Enum(
                "no",
                "newFiles",
                "allFiles",
                "sync",
                name="write_audio_tags",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=True,
        ),
        sa.Column("rename_tracks", sa.Boolean(), nullable=False),
        sa.Column("replace_illegal_characters", sa.Boolean(), nullable=False),
        sa.Column("colon_replacement_format", sa.Integer(), nullable=True),
        sa.Column("artist_folder_format", sa.String(length=500), nullable=True),
        sa.Column("standard_track_format", sa.String(length=500), nullable=True),
        sa.Column("multi_disc_track_format", sa.String(length=500), nullable=True),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_lidarr_config")),
    )
    op.create_table(
        "lidarr_root_folders",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("lidarr_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("path", sa.String(length=1024), nullable=False),
        sa.Column("path_lower", sa.String(length=1024), nullable=False),
        sa.Column("source_path", sa.String(length=1024), nullable=False),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_lidarr_root_folders")),
        sa.UniqueConstraint("lidarr_id", name=op.f("uq_lidarr_root_folders_lidarr_id")),
        sa.UniqueConstraint("path", name=op.f("uq_lidarr_root_folders_path")),
    )
    with op.batch_alter_table("lidarr_root_folders", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_lidarr_root_folders_path_lower"), ["path_lower"], unique=True
        )


def downgrade() -> None:
    with op.batch_alter_table("lidarr_root_folders", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_lidarr_root_folders_path_lower"))
    op.drop_table("lidarr_root_folders")
    op.drop_table("lidarr_config")
