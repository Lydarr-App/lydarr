from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "5aec37afc108"
down_revision: str | Sequence[str] | None = "304eb88315c2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("lyrics", schema=None) as batch_op:
        batch_op.add_column(sa.Column("match_trace", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("lyrics", schema=None) as batch_op:
        batch_op.drop_column("match_trace")
