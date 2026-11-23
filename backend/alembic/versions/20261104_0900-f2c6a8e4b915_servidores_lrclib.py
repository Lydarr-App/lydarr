import json
from collections.abc import Sequence
from urllib.parse import urlsplit
import sqlalchemy as sa
from alembic import op

revision: str = "f2c6a8e4b915"
down_revision: str | Sequence[str] | None = "e5b9d3f7a218"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
_OFICIAL = "lrclib.net"


def _es_oficial(url: str) -> bool:
    try:
        partes = urlsplit(url)
    except ValueError:
        return False
    host = (partes.hostname or "").lower()
    return partes.scheme == "https" and (
        host == _OFICIAL or host.endswith(f".{_OFICIAL}")
    )


def _utilizable(url: str) -> bool:
    try:
        partes = urlsplit(url)
        _ = partes.port
    except ValueError:
        return False
    return partes.scheme in ("http", "https") and bool(partes.hostname)


def _leer(conexion: sa.Connection, clave: str) -> tuple[bool, object]:
    fila = conexion.execute(
        sa.text("SELECT value FROM settings WHERE key = :k"), {"k": clave}
    ).first()
    if fila is None:
        return (False, None)
    try:
        return (True, json.loads(fila[0]) if isinstance(fila[0], str) else fila[0])
    except ValueError:
        return (True, fila[0])


def upgrade() -> None:
    conexion = op.get_bind()
    hay, valor = _leer(conexion, "lrclib_base_url")
    if not hay or not isinstance(valor, str):
        return
    copia = valor.strip().rstrip("/")
    if not copia or _es_oficial(copia) or (not _utilizable(copia)):
        return
    hay_lista, _lista = _leer(conexion, "lrclib_mirrors")
    if hay_lista:
        return
    conexion.execute(
        sa.text(
            "INSERT INTO settings (key, value, created_at, updated_at) VALUES ('lrclib_mirrors', :v, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ),
        {"v": json.dumps([copia])},
    )
    conexion.execute(sa.text("DELETE FROM settings WHERE key = 'lrclib_base_url'"))


def downgrade() -> None:
    conexion = op.get_bind()
    hay, lista = _leer(conexion, "lrclib_mirrors")
    if not hay:
        return
    primera = lista[0] if isinstance(lista, list) and lista else None
    hay_oficial, _oficial = _leer(conexion, "lrclib_base_url")
    if isinstance(primera, str) and primera:
        if hay_oficial:
            conexion.execute(
                sa.text("UPDATE settings SET value = :v WHERE key = 'lrclib_base_url'"),
                {"v": json.dumps(primera)},
            )
        else:
            conexion.execute(
                sa.text(
                    "INSERT INTO settings (key, value, created_at, updated_at) VALUES ('lrclib_base_url', :v, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ),
                {"v": json.dumps(primera)},
            )
    conexion.execute(sa.text("DELETE FROM settings WHERE key = 'lrclib_mirrors'"))
