from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "b593c6a69e5f"
down_revision: str | Sequence[str] | None = "b12b09cabdcb"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("files", schema=None) as batch_op:
        batch_op.add_column(sa.Column("bit_depth", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("files", schema=None) as batch_op:
        batch_op.drop_column("bit_depth")
