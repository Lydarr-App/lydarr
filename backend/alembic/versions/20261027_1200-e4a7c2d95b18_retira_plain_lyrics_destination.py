from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "e4a7c2d95b18"
down_revision: str | Sequence[str] | None = "b6e3d91a4f27"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.get_bind().execute(
        sa.text("DELETE FROM settings WHERE key = 'plain_lyrics_destination'")
    )


def downgrade() -> None:
    pass
