from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "ac0087c98489"
down_revision: str | Sequence[str] | None = "e3b6c9f5d2a4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("files", sa.Column("has_embedded_cover", sa.Boolean(), nullable=True))


def downgrade() -> None:
    op.drop_column("files", "has_embedded_cover")
