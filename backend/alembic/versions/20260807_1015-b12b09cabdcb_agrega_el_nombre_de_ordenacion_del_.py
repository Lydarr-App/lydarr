from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op
from app.services.normalizacion import normalize_text

revision: str = "b12b09cabdcb"
down_revision: str | Sequence[str] | None = "a04ed24c0b10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("artists", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("sort_name", sa.String(length=500), nullable=True)
        )
        batch_op.create_index(
            batch_op.f("ix_artists_sort_name"), ["sort_name"], unique=False
        )
    connection = op.get_bind()
    rows = connection.execute(
        sa.text("SELECT id, name FROM artists WHERE sort_name IS NULL")
    ).fetchall()
    for identifier, name in rows:
        connection.execute(
            sa.text("UPDATE artists SET sort_name = :sort WHERE id = :id"),
            {"sort": normalize_text(name or ""), "id": identifier},
        )


def downgrade() -> None:
    with op.batch_alter_table("artists", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_artists_sort_name"))
        batch_op.drop_column("sort_name")
