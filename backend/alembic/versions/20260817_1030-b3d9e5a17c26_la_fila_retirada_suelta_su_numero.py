from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "b3d9e5a17c26"
down_revision: str | Sequence[str] | None = "f7c24d8b1a35"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
_TABLAS = ("artists", "albums", "tracks")


def upgrade() -> None:
    for tabla in _TABLAS:
        with op.batch_alter_table(tabla, schema=None) as batch_op:
            batch_op.alter_column(
                "lidarr_id", existing_type=sa.Integer(), nullable=True
            )
    for tabla in _TABLAS:
        op.execute(f"UPDATE {tabla} SET lidarr_id = NULL WHERE in_catalog = 0")


def downgrade() -> None:
    condicion_pistas = "lidarr_id IS NULL OR album_id IN (SELECT id FROM albums WHERE lidarr_id IS NULL OR artist_id IN (SELECT id FROM artists WHERE lidarr_id IS NULL))"
    op.execute(
        f"UPDATE files SET track_id = NULL, catalog_status = 'uncataloged' WHERE track_id IN (SELECT id FROM tracks WHERE {condicion_pistas})"
    )
    op.execute(f"DELETE FROM tracks WHERE {condicion_pistas}")
    op.execute(
        "DELETE FROM albums WHERE lidarr_id IS NULL OR artist_id IN (SELECT id FROM artists WHERE lidarr_id IS NULL)"
    )
    op.execute(
        "DELETE FROM coverage_snapshots WHERE artist_id IN (SELECT id FROM artists WHERE lidarr_id IS NULL)"
    )
    op.execute("DELETE FROM artists WHERE lidarr_id IS NULL")
    for tabla in _TABLAS:
        with op.batch_alter_table(tabla, schema=None) as batch_op:
            batch_op.alter_column(
                "lidarr_id", existing_type=sa.Integer(), nullable=False
            )
