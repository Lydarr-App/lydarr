import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
import sqlalchemy as sa
from alembic import op

revision: str = "c9e4a1f7b253"
down_revision: str | Sequence[str] | None = "a7d4c9e2b618"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
_CAMPOS = (
    "port",
    "bind_address",
    "url_base",
    "api_key",
    "instance_name",
    "log_level",
    "auth_method",
    "local_networks",
    "trusted_hosts",
)
_FABRICA_DE_ANTES = {
    "port": 8585,
    "bind_address": "*",
    "url_base": "",
    "api_key": "",
    "instance_name": "Lydarr",
    "log_level": "info",
    "auth_method": "except_local",
    "local_networks": (),
    "trusted_hosts": (),
}
_AVISO = "trusted_hosts_dropped"
_AVISO_BIND = "bind_address_fell_back"


def _ahora() -> str:
    return datetime.now(UTC).replace(tzinfo=None).isoformat(sep=" ")


def _ya_existe(path: Path) -> bool:
    try:
        path.stat()
    except FileNotFoundError:
        return False
    return True


def upgrade() -> None:
    from app.core.config_xml import read_config_xml, write_config_xml
    from app.core.registro import get_logger
    from app.core.settings_store import (
        clean_stored_hosts,
        host_config_path,
        note_widened_access_seed,
        parse_setting,
    )

    log = get_logger("Migrations")
    conexion = op.get_bind()
    marcas = ", ".join((f":c{i}" for i in range(len(_CAMPOS))))
    params = {f"c{i}": campo for i, campo in enumerate(_CAMPOS)}
    filas = {
        clave: json.loads(valor) if isinstance(valor, str) else valor
        for clave, valor in conexion.execute(
            sa.text(f"SELECT key, value FROM settings WHERE key IN ({marcas})"), params
        )
    }
    borrar = sa.text(f"DELETE FROM settings WHERE key IN ({marcas})")
    path = host_config_path()
    if _ya_existe(path):
        conexion.execute(borrar, params)
        return
    if not conexion.execute(sa.text("SELECT COUNT(*) FROM settings")).scalar():
        return
    valores = {}
    quitados: list[str] = []
    avisos: dict[str, dict] = {}
    for campo in _CAMPOS:
        if campo not in filas:
            valores[campo] = _FABRICA_DE_ANTES[campo]
            continue
        crudo = filas[campo]
        if campo == "trusted_hosts":
            validos, quitados = clean_stored_hosts(crudo)
            crudo = validos
        valor, problema = parse_setting(campo, crudo)
        if problema is not None:
            log.warning("%s could not be moved to config.xml: %s", campo, problema)
            valor = _FABRICA_DE_ANTES[campo]
            if campo == "bind_address":
                avisos[_AVISO_BIND] = {"problem": f"BindAddress: {problema}"}
            if campo in ("local_networks", "auth_method"):
                note_widened_access_seed(campo)
        valores[campo] = valor
    write_config_xml(path, valores)
    releido = read_config_xml(path)
    if releido is None or releido.problems or releido.values != valores:
        raise RuntimeError(f"{path} does not read back what was written to it.")
    conexion.execute(borrar, params)
    log.info("The start-up and access settings moved to %s", path)
    if quitados:
        avisos[_AVISO] = {"dropped": quitados, "now_any": not valores["trusted_hosts"]}
    for clave, detalle in avisos.items():
        conexion.execute(
            sa.text(
                "INSERT INTO messages (key, level, detail, occurrences, created_at, updated_at) VALUES (:key, :level, :detail, 1, :ahora, :ahora)"
            ),
            {
                "key": clave,
                "level": "error" if clave == _AVISO_BIND else "warning",
                "detail": json.dumps(detalle),
                "ahora": _ahora(),
            },
        )


def downgrade() -> None:
    from app.core.config_xml import read_config_xml
    from app.core.settings_store import host_config_path

    leido = read_config_xml(host_config_path())
    if leido is None:
        return
    ahora = _ahora()
    for campo, valor in leido.values.items():
        op.get_bind().execute(
            sa.text(
                "INSERT INTO settings (key, value, created_at, updated_at) VALUES (:key, :value, :ahora, :ahora)"
            ),
            {
                "key": campo,
                "value": json.dumps(list(valor) if isinstance(valor, tuple) else valor),
                "ahora": ahora,
            },
        )
