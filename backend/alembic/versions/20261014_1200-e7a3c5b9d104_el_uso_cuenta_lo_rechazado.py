from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "e7a3c5b9d104"
down_revision: str | Sequence[str] | None = "d2f6a9c4e817"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "api_usage",
        sa.Column("rejected", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    with op.batch_alter_table("api_usage") as batch_op:
        batch_op.drop_column("rejected")
