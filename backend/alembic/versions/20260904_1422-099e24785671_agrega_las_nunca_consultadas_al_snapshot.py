from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "099e24785671"
down_revision: str | Sequence[str] | None = "21ee89595e53"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("coverage_snapshots", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("lyrics_never_searched", sa.Integer(), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("coverage_snapshots", schema=None) as batch_op:
        batch_op.drop_column("lyrics_never_searched")
