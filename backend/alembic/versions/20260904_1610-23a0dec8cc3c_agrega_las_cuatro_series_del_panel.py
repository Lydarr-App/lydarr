from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "23a0dec8cc3c"
down_revision: str | Sequence[str] | None = "099e24785671"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("coverage_snapshots", schema=None) as batch_op:
        batch_op.add_column(sa.Column("artists_total", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("albums_total", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("files_uncataloged", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("lyrics_invalid", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("coverage_snapshots", schema=None) as batch_op:
        batch_op.drop_column("lyrics_invalid")
        batch_op.drop_column("files_uncataloged")
        batch_op.drop_column("albums_total")
        batch_op.drop_column("artists_total")
