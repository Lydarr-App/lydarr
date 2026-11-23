from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "a3d7f1c9e526"
down_revision: str | Sequence[str] | None = "f2c6a8e4b915"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("lyrics", sa.Column("lrclib_server", sa.String()))


def downgrade() -> None:
    op.drop_column("lyrics", "lrclib_server")
