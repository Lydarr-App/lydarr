import json
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "a4d9e2c71b38"
down_revision: str | Sequence[str] | None = "f1a7c3e9b524"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
_AJUSTE = "update_check_enabled"
_TAREA = "check_for_update"


def _leer(valor: object) -> object:
    if isinstance(valor, str):
        try:
            return json.loads(valor)
        except ValueError:
            return valor
    return valor


def upgrade() -> None:
    bind = op.get_bind()
    fila = bind.execute(
        sa.text("SELECT value FROM settings WHERE key = :clave"), {"clave": _AJUSTE}
    ).fetchone()
    if fila is None:
        return
    if _leer(fila[0]) is False:
        apagadas_fila = bind.execute(
            sa.text("SELECT value FROM settings WHERE key = 'disabled_tasks'")
        ).fetchone()
        if apagadas_fila is None:
            bind.execute(
                sa.text(
                    "INSERT INTO settings (key, value, created_at, updated_at) VALUES ('disabled_tasks', :valor, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ),
                {"valor": json.dumps([_TAREA])},
            )
        else:
            apagadas = _leer(apagadas_fila[0])
            if not isinstance(apagadas, list):
                apagadas = []
            if _TAREA not in apagadas:
                bind.execute(
                    sa.text(
                        "UPDATE settings SET value = :valor WHERE key = 'disabled_tasks'"
                    ),
                    {"valor": json.dumps([*apagadas, _TAREA])},
                )
    bind.execute(sa.text("DELETE FROM settings WHERE key = :clave"), {"clave": _AJUSTE})


def downgrade() -> None:
    pass
