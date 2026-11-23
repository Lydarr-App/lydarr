import json
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "c4e8b2f91a07"
down_revision: str | Sequence[str] | None = "b97eb9b3696f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
_TAREA = "move_lrc"
_AJUSTE = "move_lrc_cron"


def _quitar_de_disabled_tasks(bind: sa.engine.Connection) -> None:
    fila = bind.execute(
        sa.text("SELECT value FROM settings WHERE key = 'disabled_tasks'")
    ).fetchone()
    if fila is None:
        return
    try:
        apagadas = json.loads(fila[0]) if isinstance(fila[0], str) else fila[0]
    except (TypeError, ValueError):
        return
    if not isinstance(apagadas, list) or _TAREA not in apagadas:
        return
    bind.execute(
        sa.text("UPDATE settings SET value = :valor WHERE key = 'disabled_tasks'"),
        {"valor": json.dumps([nombre for nombre in apagadas if nombre != _TAREA])},
    )


def _limpiar_el_aviso(bind: sa.engine.Connection) -> None:
    aviso = bind.execute(
        sa.text(
            "SELECT id, detail FROM messages WHERE key = 'task_failed' AND read_at IS NULL"
        )
    ).fetchone()
    if aviso is None:
        return
    try:
        detalle = json.loads(aviso[1]) if isinstance(aviso[1], str) else aviso[1]
    except (TypeError, ValueError):
        return
    if not isinstance(detalle, dict):
        return
    nombres = [
        nombre.strip()
        for nombre in str(detalle.get("tasks", "")).split(",")
        if nombre.strip()
    ]
    if _TAREA not in nombres:
        return
    quedan = [nombre for nombre in nombres if nombre != _TAREA]
    if not quedan:
        bind.execute(sa.text("DELETE FROM messages WHERE id = :id"), {"id": aviso[0]})
        return
    bind.execute(
        sa.text("UPDATE messages SET detail = :detalle WHERE id = :id"),
        {
            "detalle": json.dumps({**detalle, "tasks": ", ".join(quedan)}),
            "id": aviso[0],
        },
    )


def upgrade() -> None:
    bind = op.get_bind()
    _quitar_de_disabled_tasks(bind)
    _limpiar_el_aviso(bind)
    op.execute(f"DELETE FROM settings WHERE key = '{_AJUSTE}'")
    op.execute(f"DELETE FROM tasks WHERE name = '{_TAREA}'")


def downgrade() -> None:
    pass
