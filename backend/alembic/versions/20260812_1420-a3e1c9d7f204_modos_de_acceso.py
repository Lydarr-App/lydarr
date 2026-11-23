from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "a3e1c9d7f204"
down_revision: str | Sequence[str] | None = "c1f4a7b2e903"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
_SUBIDA = (
    ('"none"', '"except_local"'),
    ('"forms_except_local"', '"except_local"'),
    ('"forms"', '"always"'),
)
_BAJADA = (('"except_local"', '"forms_except_local"'), ('"always"', '"forms"'))


def _traducir(mapa: Sequence[tuple[str, str]]) -> None:
    for antes, despues in mapa:
        op.execute(
            sa.text(
                "UPDATE settings SET value = :despues WHERE key = 'auth_method' AND value = :antes"
            ).bindparams(antes=antes, despues=despues)
        )


def upgrade() -> None:
    _traducir(_SUBIDA)


def downgrade() -> None:
    _traducir(_BAJADA)
