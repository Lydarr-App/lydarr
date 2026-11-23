from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "a7d394c11a88"
down_revision: str | Sequence[str] | None = "653b34031c63"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "messages",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("key", sa.String(length=100), nullable=False),
        sa.Column(
            "level",
            sa.Enum(
                "info",
                "warning",
                "error",
                name="message_level",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("detail", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_messages")),
        sa.UniqueConstraint("key", name=op.f("uq_messages_key")),
    )
    with op.batch_alter_table("messages", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_messages_level"), ["level"], unique=False)
    op.create_table(
        "coverage_snapshots",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("captured_on", sa.Date(), nullable=False),
        sa.Column("artist_id", sa.Integer(), nullable=True),
        sa.Column("files_total", sa.Integer(), nullable=False),
        sa.Column("lyrics_synced", sa.Integer(), nullable=False),
        sa.Column("lyrics_plain", sa.Integer(), nullable=False),
        sa.Column("lyrics_instrumental", sa.Integer(), nullable=False),
        sa.Column("lyrics_missing", sa.Integer(), nullable=False),
        sa.Column("catalog_tracks_total", sa.Integer(), nullable=False),
        sa.Column("catalog_tracks_with_file", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["artist_id"],
            ["artists.id"],
            name=op.f("fk_coverage_snapshots_artist_id_artists"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_coverage_snapshots")),
        sa.UniqueConstraint("captured_on", "artist_id", name="coverage_snapshot_day"),
    )
    with op.batch_alter_table("coverage_snapshots", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_coverage_snapshots_artist_id"), ["artist_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_coverage_snapshots_captured_on"),
            ["captured_on"],
            unique=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("coverage_snapshots", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_coverage_snapshots_captured_on"))
        batch_op.drop_index(batch_op.f("ix_coverage_snapshots_artist_id"))
    op.drop_table("coverage_snapshots")
    with op.batch_alter_table("messages", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_messages_level"))
    op.drop_table("messages")
