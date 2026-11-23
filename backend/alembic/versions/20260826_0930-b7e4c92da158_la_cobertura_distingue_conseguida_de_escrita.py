from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "b7e4c92da158"
down_revision: str | None = "4c9d8e2fa713"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("coverage_snapshots") as batch:
        batch.add_column(
            sa.Column(
                "lyrics_expected_on_disk",
                sa.Integer(),
                nullable=False,
                server_default="0",
            )
        )
        batch.add_column(
            sa.Column(
                "lyrics_written", sa.Integer(), nullable=False, server_default="0"
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("coverage_snapshots") as batch:
        batch.drop_column("lyrics_written")
        batch.drop_column("lyrics_expected_on_disk")
