from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "b6e3d91a4f27"
down_revision: str | Sequence[str] | None = "d2b8f4a61c07"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _lapidas(con: sa.Connection) -> list[tuple[int, str]]:
    origenes = {
        str(desde).lower()
        for (desde,) in con.execute(
            sa.text(
                "SELECT json_extract(detail, '$.from') FROM action_log WHERE action = 'reconcile_run' AND json_valid(detail) AND json_extract(detail, '$.event') = 'file_moved'"
            )
        )
        if desde
    }
    if not origenes:
        return []
    filas = list(
        con.execute(
            sa.text(
                "SELECT id, status, path_lower FROM files AS f WHERE f.status IN ('missing', 'replaced') AND EXISTS (SELECT 1 FROM files AS otra WHERE otra.audio_hash = f.audio_hash AND otra.id <> f.id)"
            )
        )
    )
    return [(fila, estado) for fila, estado, ruta in filas if ruta in origenes]


def upgrade() -> None:
    con = op.get_bind()
    lapidas = _lapidas(con)
    if not lapidas:
        return
    reemplazadas = [fila for fila, estado in lapidas if estado == "replaced"]
    for fila in reemplazadas:
        con.execute(
            sa.text("DELETE FROM quality_changes WHERE old_file_id = :fila"),
            {"fila": fila},
        )
        con.execute(
            sa.text(
                "DELETE FROM action_log WHERE action = 'file_replaced' AND json_valid(detail) AND json_extract(detail, '$.old_file_id') = :fila"
            ),
            {"fila": fila},
        )
    for fila, _estado in lapidas:
        con.execute(
            sa.text(
                "UPDATE files SET status = 'moved', replaced_by_id = NULL, missing_scans = 0 WHERE id = :fila"
            ),
            {"fila": fila},
        )


def downgrade() -> None:
    pass
