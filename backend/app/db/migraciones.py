from __future__ import annotations
import asyncio
import os
import shutil
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from app.core.config import get_settings
from app.core.privado import BACKUP_PREFIX, SIDECARS, nuevo_privado
from app.core.registro import get_logger, mask_secrets
from app.core.settings_store import host_config_path
from app.services import presencia

_BACKEND = Path(__file__).resolve().parents[2]
log = get_logger("Migrations")
PUBLIC_REASON = (
    "Lydarr cannot start, so it is not serving. The technical log has the details."
)


@dataclass(frozen=True)
class Unavailable:
    detail: str
    public: str = PUBLIC_REASON


QUICK_CHECK_LIMIT = 10


def quick_check(database: Path) -> list[str]:
    conexion = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    try:
        filas = conexion.execute(f"PRAGMA quick_check({QUICK_CHECK_LIMIT})").fetchall()
    except sqlite3.DatabaseError as error:
        return [str(error)]
    finally:
        conexion.close()
    problemas = [str(fila[0]) for fila in filas]
    return [] if problemas == ["ok"] else problemas


def alembic_config() -> Config:
    return Config(str(_BACKEND / "alembic.ini"))


def upgrade_to_head() -> None:
    settings = get_settings()
    settings.ensure_db_directory()
    command.upgrade(alembic_config(), "head")


def revision_of(database: Path) -> str | None:
    with closing(sqlite3.connect(f"file:{database}?mode=ro", uri=True)) as conexion:
        tablas = {
            nombre
            for (nombre,) in conexion.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        if "alembic_version" not in tablas:
            return None
        fila = conexion.execute("SELECT version_num FROM alembic_version").fetchone()
    return None if fila is None else str(fila[0])


def _previous_version(database: Path) -> str | None:
    from app import __version__

    try:
        with closing(sqlite3.connect(f"file:{database}?mode=ro", uri=True)) as conexion:
            fila = conexion.execute(
                "SELECT version FROM app_versions WHERE version != ? ORDER BY last_started_at DESC LIMIT 1",
                (__version__,),
            ).fetchone()
    except sqlite3.Error:
        return None
    return None if fila is None else str(fila[0])


def known_revision(script: ScriptDirectory, revision: str) -> bool:
    try:
        return script.get_revision(revision) is not None
    except Exception:
        return False


def backup_copy(
    database: Path, backups: Path, stamp: str, kind: str = "pre_migration"
) -> Path:
    from app import __version__

    backups.mkdir(parents=True, exist_ok=True)
    destino = backups / f"{BACKUP_PREFIX}{kind}_v{__version__}_{stamp}.db"
    temporal = backups / f".{destino.name}.tmp"
    try:
        nuevo_privado(temporal)
        with (
            closing(sqlite3.connect(database)) as origen,
            closing(sqlite3.connect(temporal)) as copia,
        ):
            origen.backup(copia)
        with temporal.open("rb") as escrito:
            os.fsync(escrito.fileno())
        os.replace(temporal, destino)
    finally:
        temporal.unlink(missing_ok=True)
    return destino


def _remove_sidecars(database: Path) -> None:
    for sufijo in SIDECARS:
        Path(f"{database}{sufijo}").unlink(missing_ok=True)


def restore_copy(backup: Path, database: Path) -> None:
    temporal = database.with_name(f".{database.name}.restore.tmp")
    try:
        nuevo_privado(temporal)
        shutil.copyfile(backup, temporal)
        with temporal.open("rb") as escrito:
            os.fsync(escrito.fileno())
        _remove_sidecars(database)
        os.replace(temporal, database)
    finally:
        temporal.unlink(missing_ok=True)


def open_database(config: Config | None = None) -> Unavailable | None:
    from app.core.registro import local_now

    settings = get_settings()
    config = config or alembic_config()
    database = settings.database_path
    try:
        settings.ensure_db_directory()
        script = ScriptDirectory.from_config(config)
        head = script.get_current_head()
        habia = presencia.exists(database)
        host_previo = host_config_path()
        habia_host = presencia.exists(host_previo)
        existe = presencia.is_file(database) and database.stat().st_size > 0
        actual = revision_of(database) if existe else None
    except (OSError, sqlite3.DatabaseError) as error:
        log.error("The database at %s cannot be opened: %s", database, error)
        return Unavailable(
            f"The database at {database} cannot be opened: {error}. Restore the most recent good backup from {settings.backups_path}."
        )
    if actual is not None and actual == head:
        return None
    if actual is not None and (not known_revision(script, actual)):
        log.error(
            "The database at %s is at revision %s, which this version of Lydarr does not know: it comes from a newer version. Nothing was changed",
            database,
            actual,
        )
        mas_nueva = _previous_version(database)
        cual = f"Lydarr {mas_nueva}" if mas_nueva else "the newer version"
        return Unavailable(
            f"The database at {database} comes from a newer version of Lydarr (revision {actual}), so this one cannot use it. Nothing was changed. Run {cual}, or restore a backup made by this one from {settings.backups_path}."
        )
    respaldo: Path | None = None
    if existe:
        problemas = quick_check(database)
        if problemas:
            log.error(
                "The database failed its integrity check, so it was not migrated: %s",
                "; ".join(problemas),
            )
            return Unavailable(
                f"The database at {database} failed its integrity check, so it was not migrated: {'; '.join(problemas)}. Restore the most recent good backup from {settings.backups_path}."
            )
        stamp = local_now().strftime("%Y%m%d_%H%M%S")
        try:
            respaldo = backup_copy(database, settings.backups_path, stamp)
        except (OSError, sqlite3.Error) as error:
            log.error(
                "The backup before migrating failed, so nothing was migrated: %s", error
            )
            return Unavailable(
                f"The backup before migrating could not be made in {settings.backups_path}: {error}. Nothing was migrated."
            )
        log.info("Backup before migrating -> %s", respaldo)
    try:
        if not habia:
            nuevo_privado(database)
        command.upgrade(config, "head")
    except Exception as error:
        log.exception("The migration to %s failed", head)
        if not habia_host:
            host_previo.unlink(missing_ok=True)
        return _undo(database, respaldo, head, error, creada=not habia)
    return None


def _undo(
    database: Path,
    respaldo: Path | None,
    head: str | None,
    error: Exception,
    *,
    creada: bool,
) -> Unavailable:
    motivo = mask_secrets(f"{type(error).__name__}: {error}")
    try:
        if respaldo is None:
            if creada:
                database.unlink(missing_ok=True)
            else:
                database.write_bytes(b"")
            _remove_sidecars(database)
            log.error("The new database was removed, so the next start begins clean")
            return Unavailable(
                f"Creating the database at {database} failed ({motivo}). What was created was removed, so the next start begins clean."
            )
        restore_copy(respaldo, database)
    except OSError as fallo:
        log.error(
            "The database could not be restored from %s: %s. Restore it by hand",
            respaldo,
            fallo,
        )
        return Unavailable(
            f"The migration to {head} failed ({motivo}), and putting the database back failed too ({fallo}). Stop Lydarr and copy {respaldo} over {database}."
        )
    log.error("The database was restored from %s, as it was before migrating", respaldo)
    from app import __version__

    anterior = _previous_version(database)
    volver = (
        f"set the Lydarr image back to {anterior}, the version you had before."
        if anterior
        else "set the Lydarr image back to the version you had before."
    )
    return Unavailable(
        f"Updating your database for Lydarr {__version__} failed.\n\nYour data is safe: the database was restored from {respaldo}, as it was before. This version of Lydarr cannot run on it.\n\nTo get Lydarr running again:\n1. In your docker-compose file, {volver}\n2. Run: docker compose pull && docker compose up -d\n\nTo report it, include the technical log from {get_settings().logs_dir / 'lydarr.txt'}.\n\nTechnical detail: database revision {head}, {motivo}."
    )


async def open_database_async() -> Unavailable | None:
    return await asyncio.to_thread(open_database)
