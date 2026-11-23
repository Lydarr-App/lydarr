from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "a8c4e1f6b302"
down_revision: str | Sequence[str] | None = "f1b8d6e2a907"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "webhook_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("received_at", sa.DateTime(), nullable=False),
        sa.Column("processed_at", sa.DateTime(), nullable=False),
        sa.Column(
            "mode",
            sa.Enum(
                "normal",
                "avalanche",
                name="webhook_mode",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column(
            "outcome",
            sa.Enum(
                "synced",
                "root_not_resolved",
                "lidarr_down",
                "covered",
                "deferred",
                "failed",
                name="webhook_outcome",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("artist_name", sa.String(length=300), nullable=True),
        sa.Column("lidarr_id", sa.Integer(), nullable=True),
        sa.Column("mbid", sa.String(length=64), nullable=True),
        sa.Column("events", sa.JSON(), nullable=False),
        sa.Column("artists", sa.Integer(), nullable=False),
        sa.Column("lyrics_found", sa.Integer(), nullable=False),
        sa.Column("detail", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_webhook_runs")),
    )
    with op.batch_alter_table("webhook_runs") as batch_op:
        batch_op.create_index("ix_webhook_runs_processed_at", ["processed_at"])


def downgrade() -> None:
    with op.batch_alter_table("webhook_runs") as batch_op:
        batch_op.drop_index("ix_webhook_runs_processed_at")
    op.drop_table("webhook_runs")
