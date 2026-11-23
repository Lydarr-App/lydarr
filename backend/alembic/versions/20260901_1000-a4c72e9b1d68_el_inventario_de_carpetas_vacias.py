from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "a4c72e9b1d68"
down_revision: str | Sequence[str] | None = "f3b8d61e405a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "empty_folders",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("path", sa.String(length=1024), nullable=False),
        sa.Column("path_lower", sa.String(length=1024), nullable=False),
        sa.Column("detected_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_empty_folders")),
        sa.UniqueConstraint("path", name=op.f("uq_empty_folders_path")),
        sa.UniqueConstraint("path_lower", name=op.f("uq_empty_folders_path_lower")),
    )


def downgrade() -> None:
    op.drop_table("empty_folders")
