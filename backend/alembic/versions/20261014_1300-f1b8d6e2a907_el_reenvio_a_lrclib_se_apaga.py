from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "f1b8d6e2a907"
down_revision: str | Sequence[str] | None = "e7a3c5b9d104"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.get_bind().execute(
        sa.text("DELETE FROM settings WHERE key = 'lrclib_api_forwards'")
    )


def downgrade() -> None:
    pass
