from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "f5c1a8e3b927"
down_revision: str | Sequence[str] | None = "e2b7c4d9a316"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("lyrics", sa.Column("synced_offer", sa.JSON()))
    op.add_column("lyrics", sa.Column("synced_offer_declined_at", sa.DateTime()))


def downgrade() -> None:
    op.drop_column("lyrics", "synced_offer_declined_at")
    op.drop_column("lyrics", "synced_offer")
