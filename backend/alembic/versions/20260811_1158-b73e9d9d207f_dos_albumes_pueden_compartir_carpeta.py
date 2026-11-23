from collections.abc import Sequence
from alembic import op

revision: str = "b73e9d9d207f"
down_revision: str | Sequence[str] | None = "8640ed6b6e29"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("albums", schema=None) as batch_op:
        batch_op.drop_constraint("uq_albums_path_lower", type_="unique")
        batch_op.create_index("ix_albums_path_lower", ["path_lower"])


def downgrade() -> None:
    op.execute(
        "\n        UPDATE albums SET path = NULL, path_lower = NULL\n        WHERE path_lower IS NOT NULL AND id NOT IN (\n            SELECT MIN(id) FROM albums WHERE path_lower IS NOT NULL\n            GROUP BY path_lower\n        )\n        "
    )
    with op.batch_alter_table("albums", schema=None) as batch_op:
        batch_op.drop_index("ix_albums_path_lower")
        batch_op.create_unique_constraint("uq_albums_path_lower", ["path_lower"])
