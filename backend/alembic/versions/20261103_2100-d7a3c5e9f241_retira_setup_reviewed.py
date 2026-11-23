from collections.abc import Sequence
from alembic import op

revision: str = "d7a3c5e9f241"
down_revision: str | Sequence[str] | None = "c4e8a2f6b917"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("DELETE FROM settings WHERE key = 'setup_reviewed'")


def downgrade() -> None:
    pass
