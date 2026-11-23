from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "d5a1c7f34b12"
down_revision: str | Sequence[str] | None = "c4e8b2f91a07"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    resultado = bind.execute(
        sa.text(
            "UPDATE lyrics SET source = 'lrclib' WHERE source = 'manual_external' AND lrclib_id IS NOT NULL"
        )
    )
    print(f"letras devueltas a lrclib: {resultado.rowcount}")


def downgrade() -> None:
    pass
