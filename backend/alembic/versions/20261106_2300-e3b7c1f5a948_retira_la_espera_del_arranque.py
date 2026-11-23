from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "e3b7c1f5a948"
down_revision: str | Sequence[str] | None = "d1e5a9c3f726"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
_CLAVES = ("lidarr_startup_timeout_s", "lidarr_startup_max_wait_s")


def upgrade() -> None:
    conexion = op.get_bind()
    for clave in _CLAVES:
        conexion.execute(sa.text("DELETE FROM settings WHERE key = :k"), {"k": clave})


def downgrade() -> None:
    pass
