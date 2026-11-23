from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "e5b91c3a7d18"
down_revision: str | Sequence[str] | None = "a3e1c9d7f204"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("lock_owner", sa.String(length=40), nullable=True))
    op.add_column("tasks", sa.Column("lock_expires_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("tasks", "lock_expires_at")
    op.drop_column("tasks", "lock_owner")
