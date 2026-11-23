from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "e2b7c4d9a316"
down_revision: str | Sequence[str] | None = "d7a3e9c2f184"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("files", sa.Column("foreign_txt_fingerprint", sa.String(length=64)))
    op.add_column("files", sa.Column("foreign_txt_kept", sa.String(length=64)))
    op.add_column("files", sa.Column("capture_rejected", sa.JSON()))


def downgrade() -> None:
    op.drop_column("files", "capture_rejected")
    op.drop_column("files", "foreign_txt_kept")
    op.drop_column("files", "foreign_txt_fingerprint")
