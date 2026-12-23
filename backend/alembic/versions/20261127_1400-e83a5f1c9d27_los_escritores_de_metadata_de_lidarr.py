from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "e83a5f1c9d27"
down_revision: str | Sequence[str] | None = "d71c4e9a2b58"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("lidarr_config") as batch_op:
        batch_op.add_column(sa.Column("metadata_writers", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("lidarr_config") as batch_op:
        batch_op.drop_column("metadata_writers")
