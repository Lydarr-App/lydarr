from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "a7d4c9e2b618"
down_revision: str | Sequence[str] | None = "e3b7c1f5a948"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("lyrics", sa.Column("provenance_doubt", sa.JSON()))


def downgrade() -> None:
    op.drop_column("lyrics", "provenance_doubt")
