import json
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "b8e2d4f6a137"
down_revision: str | Sequence[str] | None = "a3d7e1b5c942"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
_FABRICA = "/music"
_CLAVES = ("lidarr_path_prefix", "local_path_prefix")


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


def _par_heredado(conexion: sa.Connection) -> tuple[str, str] | None:
    hay_origen, origen = _leer(conexion, "lidarr_path_prefix")
    hay_destino, destino = _leer(conexion, "local_path_prefix")
    if not hay_origen and (not hay_destino):
        return None
    origen = origen if hay_origen else _FABRICA
    destino = destino if hay_destino else _FABRICA
    if not isinstance(origen, str) or not isinstance(destino, str):
        return None
    origen, destino = (origen.strip(), destino.strip())
    if not origen.rstrip("/") or not destino:
        return None
    if origen.rstrip("/") == destino.rstrip("/"):
        return None
    return (origen, destino)


def upgrade() -> None:
    conexion = op.get_bind()
    par = _par_heredado(conexion)
    if par is not None:
        hay, pares = _leer(conexion, "path_mappings")
        lista = list(pares) if hay and isinstance(pares, list) else []
        clave = par[0].rstrip("/").lower()
        cubierto = any(
            (
                isinstance(otro, list)
                and len(otro) == 2
                and isinstance(otro[0], str)
                and (otro[0].rstrip("/").lower() == clave)
                for otro in lista
            )
        )
        if not cubierto:
            lista.append(list(par))
            valor = json.dumps(lista)
            if hay:
                conexion.execute(
                    sa.text(
                        "UPDATE settings SET value = :v, updated_at = CURRENT_TIMESTAMP WHERE key = 'path_mappings'"
                    ),
                    {"v": valor},
                )
            else:
                conexion.execute(
                    sa.text(
                        "INSERT INTO settings (key, value, created_at, updated_at) VALUES ('path_mappings', :v, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                    ),
                    {"v": valor},
                )
    for clave in _CLAVES:
        conexion.execute(sa.text("DELETE FROM settings WHERE key = :k"), {"k": clave})


def downgrade() -> None:
    pass
