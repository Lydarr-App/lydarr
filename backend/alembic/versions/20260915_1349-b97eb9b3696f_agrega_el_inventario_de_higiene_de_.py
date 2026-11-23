from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "b97eb9b3696f"
down_revision: str | Sequence[str] | None = "ac0087c98489"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "foreign_files",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("path", sa.String(length=1024), nullable=False),
        sa.Column("path_lower", sa.String(length=1024), nullable=False),
        sa.Column("folder_lower", sa.String(length=1024), nullable=False),
        sa.Column("extension", sa.String(length=32), nullable=False),
        sa.Column("size", sa.Integer(), nullable=True),
        sa.Column("detected_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("path"),
        sa.UniqueConstraint("path_lower"),
    )
    op.create_index(
        "ix_foreign_files_folder_lower", "foreign_files", ["folder_lower"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_foreign_files_folder_lower", table_name="foreign_files")
    op.drop_table("foreign_files")
