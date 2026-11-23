from collections.abc import Sequence
from alembic import op

revision: str = "a3d7e1b5c942"
down_revision: str | Sequence[str] | None = "f5c1a8e3b927"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("UPDATE files SET audio_hash = NULL WHERE codec = 'ape'")


def downgrade() -> None:
    pass
