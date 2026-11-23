from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "d2f6a9c4e817"
down_revision: str | Sequence[str] | None = "b5e1d7a3c962"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.get_bind().execute(
        sa.text("DELETE FROM settings WHERE key = 'search_uncataloged'")
    )


def downgrade() -> None:
    pass
