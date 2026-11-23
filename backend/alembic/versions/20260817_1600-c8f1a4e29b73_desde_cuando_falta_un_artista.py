from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "c8f1a4e29b73"
down_revision: str | Sequence[str] | None = "b3d9e5a17c26"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("artists", schema=None) as batch_op:
        batch_op.add_column(sa.Column("missing_since", sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("artists", schema=None) as batch_op:
        batch_op.drop_column("missing_since")
