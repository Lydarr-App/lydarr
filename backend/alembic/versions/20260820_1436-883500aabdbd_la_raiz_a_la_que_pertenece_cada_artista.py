from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "883500aabdbd"
down_revision: str | Sequence[str] | None = "a5e83c17b942"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("artists", schema=None) as batch_op:
        batch_op.add_column(sa.Column("root_folder_id", sa.Integer(), nullable=True))
        batch_op.create_index(
            batch_op.f("ix_artists_root_folder_id"), ["root_folder_id"], unique=False
        )
        batch_op.create_foreign_key(
            batch_op.f("fk_artists_root_folder_id_lidarr_root_folders"),
            "lidarr_root_folders",
            ["root_folder_id"],
            ["id"],
            ondelete="SET NULL",
        )
    with op.batch_alter_table("lidarr_root_folders", schema=None) as batch_op:
        batch_op.alter_column(
            "path", existing_type=sa.VARCHAR(length=1024), nullable=True
        )
        batch_op.alter_column(
            "path_lower", existing_type=sa.VARCHAR(length=1024), nullable=True
        )


def downgrade() -> None:
    op.execute("DELETE FROM lidarr_root_folders WHERE path IS NULL")
    with op.batch_alter_table("lidarr_root_folders", schema=None) as batch_op:
        batch_op.alter_column(
            "path_lower", existing_type=sa.VARCHAR(length=1024), nullable=False
        )
        batch_op.alter_column(
            "path", existing_type=sa.VARCHAR(length=1024), nullable=False
        )
    with op.batch_alter_table("artists", schema=None) as batch_op:
        batch_op.drop_constraint(
            batch_op.f("fk_artists_root_folder_id_lidarr_root_folders"),
            type_="foreignkey",
        )
        batch_op.drop_index(batch_op.f("ix_artists_root_folder_id"))
        batch_op.drop_column("root_folder_id")
