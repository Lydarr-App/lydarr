from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "d050f35cd281"
down_revision: str | Sequence[str] | None = "a7d394c11a88"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("tracks", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("lidarr_file_path", sa.String(length=1024), nullable=True)
        )
        batch_op.add_column(
            sa.Column("lidarr_file_path_lower", sa.String(length=1024), nullable=True)
        )
        batch_op.create_index(
            batch_op.f("ix_tracks_lidarr_file_path_lower"),
            ["lidarr_file_path_lower"],
            unique=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("tracks", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_tracks_lidarr_file_path_lower"))
        batch_op.drop_column("lidarr_file_path_lower")
        batch_op.drop_column("lidarr_file_path")
