from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "b7e1c4a9d352"
down_revision: str | Sequence[str] | None = "f6b2d8e4a173"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("lidarr_config", sa.Column("scrub_audio_tags", sa.Boolean()))


def downgrade() -> None:
    op.drop_column("lidarr_config", "scrub_audio_tags")
