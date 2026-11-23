from __future__ import annotations
import re
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "a4e1c8f27b93"
down_revision: str | Sequence[str] | None = "c7a3e9d1b250"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
_RELLENO = frozenset({"instrumental"})
_MARCA = re.compile("\\[\\d{1,3}:\\d{1,2}(?:[.:]\\d{1,3})?\\]")
_ETIQUETA = re.compile("^\\[[a-zA-Z#][a-zA-Z0-9#_-]*:.*\\]$")


def _es_relleno(texto: str | None) -> bool:
    if not texto or not texto.strip():
        return False
    for linea in texto.splitlines():
        linea = linea.strip()
        if not linea or _ETIQUETA.match(linea):
            continue
        verso = _MARCA.sub("", linea)
        limpio = "".join((c for c in verso.casefold() if c.isalnum()))
        if limpio and limpio not in _RELLENO:
            return False
    return True


def upgrade() -> None:
    conexion = op.get_bind()
    filas = conexion.execute(
        sa.text(
            "SELECT id, synced_content, plain_content FROM lyrics WHERE source = 'lrclib' AND status IN ('synced', 'plain')"
        )
    ).fetchall()
    for fila_id, sincronizada, plana in filas:
        contenidos = [texto for texto in (sincronizada, plana) if texto]
        if contenidos and all((_es_relleno(texto) for texto in contenidos)):
            conexion.execute(
                sa.text(
                    "UPDATE lyrics SET status = 'possible_instrumental', synced_content = NULL, plain_content = NULL WHERE id = :id"
                ),
                {"id": fila_id},
            )


def downgrade() -> None:
    pass
