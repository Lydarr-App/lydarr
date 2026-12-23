from __future__ import annotations
import json
import os
import re
import secrets
import shutil
import sqlite3
import stat
import zipfile
import zlib
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import BinaryIO
from app.core.config import get_settings
from app.core.privado import BACKUP_PREFIX, nuevo_privado
from app.core.registro import get_logger
from app.services import apertura, presencia

log = get_logger("Backup")
_NOMBRE = re.compile(f"^{re.escape(BACKUP_PREFIX)}[A-Za-z0-9._+-]+\\.(?:zip|db)$")
_PARTES = re.compile(
    f"^{re.escape(BACKUP_PREFIX)}(?:(?P<tipo>backup|pre_migration|pre_restore)_v(?P<version>.+?)_)?(?P<fecha>\\d{{8}}_\\d{{6}})\\.(?:zip|db)$"
)
_TIPOS = {
    None: "backup",
    "backup": "backup",
    "pre_migration": "before_migration",
    "pre_restore": "before_restore",
}
MESSAGE_BACKUP_RESTORED = "backup_restored"
MESSAGE_BACKUP_RESTORE_FAILED = "backup_restore_failed"
_TOPE_MINIMO = 512 << 20
_DE_ESTA_INSTALACION = (
    "auth_username",
    "auth_password_hash",
    "auth_secret",
    "webhook_token",
    "recycle_enabled",
    "lrclib_api_requires_key",
)
_MARCAS = ", ".join("?" * len(_DE_ESTA_INSTALACION))
_SIN_DESCARGAR = (
    "lidarr_api_key",
    "plex_token",
    "auth_password_hash",
    "auth_secret",
    "webhook_token",
)
_MIEMBRO = "lydarr.db"
_DE_ESTE_ARRANQUE: dict[str, str | None] | None = None


class BackupNotFound(LookupError):
    pass


class BackupUnusable(ValueError):
    pass


@dataclass(frozen=True)
class Backup:
    name: str
    kind: str
    version: str | None
    created: datetime | None
    size: int


def _carpeta() -> Path:
    return get_settings().backups_path


def _marca() -> Path:
    return get_settings().config_dir / "restore-pending"


def _resultado() -> Path:
    return get_settings().config_dir / "restore-result.json"


def _leer(nombre: str, tamano: int) -> Backup | None:
    partes = _PARTES.match(nombre)
    if partes is None:
        return None
    try:
        creado = datetime.strptime(partes["fecha"], "%Y%m%d_%H%M%S")
    except ValueError:
        creado = None
    return Backup(
        name=nombre,
        kind=_TIPOS[partes["tipo"]],
        version=partes["version"],
        created=creado,
        size=tamano,
    )


def list_backups() -> list[Backup]:
    carpeta = _carpeta()
    try:
        entradas = list(carpeta.iterdir())
    except FileNotFoundError:
        return []
    respaldos = []
    for entrada in entradas:
        if not _NOMBRE.match(entrada.name):
            continue
        try:
            datos = entrada.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(datos.st_mode):
            continue
        leido = _leer(entrada.name, datos.st_size)
        if leido is not None:
            respaldos.append(leido)
    return sorted(
        respaldos, key=lambda r: (r.created or datetime.min, r.name), reverse=True
    )


def resolve(nombre: str) -> Path:
    if not _NOMBRE.fullmatch(nombre) or _PARTES.fullmatch(nombre) is None:
        raise BackupNotFound(nombre)
    ruta = _carpeta() / nombre
    try:
        datos = ruta.lstat()
    except FileNotFoundError:
        raise BackupNotFound(nombre) from None
    if not stat.S_ISREG(datos.st_mode):
        raise BackupNotFound(nombre)
    return ruta


def open_backup(nombre: str) -> int:
    ruta = resolve(nombre)
    try:
        return apertura.open_regular(ruta)
    except (OSError, apertura.NotOpenable):
        raise BackupNotFound(nombre) from None


def delete(nombre: str) -> None:
    resolve(nombre).unlink()
    log.info("Backup %s deleted", nombre)


def _tope_de_la_base() -> int:
    base = get_settings().database_path
    try:
        actual = base.stat().st_size
    except OSError:
        actual = 0
    return max(2 * actual, _TOPE_MINIMO)


def _demasiado(nombre: str, tope: int) -> str:
    return f"{nombre} holds a database larger than {tope // (1 << 20)} MB"


def _extraer(respaldo: Path, destino: Path) -> None:
    with respaldo.open("rb") as origen:
        _extraer_de(origen, respaldo.name, destino)


def _extraer_de(origen: BinaryIO, nombre: str, destino: Path) -> None:
    nuevo_privado(destino)
    if nombre.endswith(".db"):
        with destino.open("wb") as copia:
            shutil.copyfileobj(origen, copia)
        return
    try:
        with zipfile.ZipFile(origen) as archivo:
            try:
                miembro = archivo.getinfo(_MIEMBRO)
            except KeyError:
                raise BackupUnusable(f"{nombre} has no {_MIEMBRO}") from None
            tope = _tope_de_la_base()
            with archivo.open(miembro) as datos, destino.open("wb") as copia:
                copiado = 0
                while trozo := datos.read(1 << 20):
                    copiado += len(trozo)
                    if copiado > tope:
                        raise BackupUnusable(_demasiado(nombre, tope))
                    copia.write(trozo)
    except (zipfile.BadZipFile, zlib.error, RuntimeError, EOFError) as error:
        raise BackupUnusable(f"{nombre} is not a valid zip: {error}") from None


def _sin_secretos(base: Path) -> None:
    from app.services.credenciales import MASKED_URLS, masked

    urls = tuple(sorted(MASKED_URLS))
    try:
        with closing(sqlite3.connect(base)) as conexion:
            conexion.execute("PRAGMA journal_mode=DELETE")
            with conexion:
                conexion.execute(
                    f"DELETE FROM settings WHERE key IN ({', '.join('?' * len(_SIN_DESCARGAR))})",
                    _SIN_DESCARGAR,
                )
                filas = conexion.execute(
                    f"SELECT key, value FROM settings WHERE key IN ({', '.join('?' * len(urls))})",
                    urls,
                ).fetchall()
                for clave, valor in filas:
                    try:
                        limpio = json.dumps(masked(clave, json.loads(valor)))
                    except (TypeError, ValueError):
                        conexion.execute("DELETE FROM settings WHERE key = ?", (clave,))
                        continue
                    conexion.execute(
                        "UPDATE settings SET value = ? WHERE key = ?", (limpio, clave)
                    )
            conexion.execute("VACUUM")
    except sqlite3.DatabaseError as error:
        raise BackupUnusable(f"{base.name} is not a Lydarr database: {error}") from None


def open_download(nombre: str) -> int:
    marca = secrets.token_hex(8)
    base = _carpeta() / f".{BACKUP_PREFIX}download_{marca}.db.tmp"
    salida = _carpeta() / f".{BACKUP_PREFIX}download_{marca}.zip.tmp"
    try:
        with os.fdopen(open_backup(nombre), "rb") as origen:
            _extraer_de(origen, nombre, base)
        _sin_secretos(base)
        servir = base
        if nombre.endswith(".zip"):
            nuevo_privado(salida)
            with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as archivo:
                archivo.write(base, _MIEMBRO)
            servir = salida
        return os.open(servir, os.O_RDONLY | os.O_CLOEXEC)
    finally:
        for ruta in (base, salida, base.with_name(base.name + "-journal")):
            ruta.unlink(missing_ok=True)


def _comprobar(base: Path, nombre: str) -> None:
    from alembic.script import ScriptDirectory
    from app.db.migraciones import (
        alembic_config,
        known_revision,
        quick_check,
        revision_of,
    )

    problemas = quick_check(base)
    if problemas:
        raise BackupUnusable(
            f"{nombre} failed its integrity check: {'; '.join(problemas)}"
        )
    try:
        revision = revision_of(base)
    except sqlite3.DatabaseError as error:
        raise BackupUnusable(f"{nombre} is not a database: {error}") from None
    if revision is None:
        raise BackupUnusable(f"{nombre} is not a Lydarr database")
    if not known_revision(ScriptDirectory.from_config(alembic_config()), revision):
        raise BackupUnusable(
            f"{nombre} comes from a newer version of Lydarr, so this one cannot use it"
        )


def _conservar_lo_de_esta_instalacion(base: Path, candidata: Path) -> None:
    actuales: list[tuple[str, str, str, str]] = []
    if presencia.is_file(base):
        try:
            with closing(sqlite3.connect(f"file:{base}?mode=ro", uri=True)) as conexion:
                actuales = conexion.execute(
                    f"SELECT key, value, created_at, updated_at FROM settings WHERE key IN ({_MARCAS})",
                    tuple(_DE_ESTA_INSTALACION),
                ).fetchall()
        except sqlite3.Error as error:
            log.warning("The current access settings cannot be read: %s", error)
    with closing(sqlite3.connect(candidata)) as conexion, conexion:
        conexion.execute(
            f"DELETE FROM settings WHERE key IN ({_MARCAS})",
            tuple(_DE_ESTA_INSTALACION),
        )
        conexion.executemany(
            "INSERT INTO settings (key, value, created_at, updated_at) VALUES (?, ?, ?, ?)",
            actuales,
        )


def _sin_triggers_ni_vistas(base: Path) -> None:
    with closing(sqlite3.connect(base)) as conexion, conexion:
        objetos = conexion.execute(
            "SELECT type, name FROM sqlite_master WHERE type IN ('trigger', 'view')"
        ).fetchall()
        for tipo, nombre in objetos:
            sentencia = "DROP TRIGGER" if tipo == "trigger" else "DROP VIEW"
            conexion.execute(
                f'{sentencia} IF EXISTS "{nombre.replace(chr(34), chr(34) * 2)}"'
            )
            log.warning(
                "The backup had a %s %s, not part of Lydarr: dropped", tipo, nombre
            )


def _soltar_su_candado(base: Path) -> None:
    with closing(sqlite3.connect(base)) as conexion, conexion:
        conexion.execute(
            "UPDATE tasks SET running = 0, locked_at = NULL, lock_owner = NULL, lock_expires_at = NULL, last_status = 'complete' WHERE name = 'backup_database' AND running = 1"
        )


def _candidata(stamp: str) -> Path:
    return _carpeta() / f".{BACKUP_PREFIX}restore_{stamp}.db.tmp"


def request_restore(nombre: str) -> None:
    from app.core.registro import local_now

    respaldo = resolve(nombre)
    candidata = _candidata(local_now().strftime("%Y%m%d_%H%M%S"))
    try:
        _extraer(respaldo, candidata)
        _comprobar(candidata, nombre)
    finally:
        candidata.unlink(missing_ok=True)
    marca = _marca()
    temporal = marca.with_name(f".{marca.name}.tmp")
    temporal.write_text(nombre)
    temporal.replace(marca)
    log.warning("Restore of %s requested; it is applied when Lydarr starts", nombre)


def _anotar(resultado: dict[str, str]) -> None:
    try:
        _resultado().write_text(json.dumps(resultado))
    except OSError as error:
        log.error("Could not record the outcome of the restore: %s", error)


def apply_pending() -> Path | None:
    from app.core.registro import local_now
    from app.db.migraciones import backup_copy, restore_copy

    marca = _marca()
    try:
        nombre = marca.read_text().strip()
    except FileNotFoundError:
        return None
    except OSError as error:
        log.error("The pending restore cannot be read: %s", error)
        return None
    marca.unlink(missing_ok=True)
    settings = get_settings()
    base = settings.database_path
    stamp = local_now().strftime("%Y%m%d_%H%M%S")
    candidata = _candidata(stamp)
    try:
        respaldo = resolve(nombre)
        _extraer(respaldo, candidata)
        _comprobar(candidata, nombre)
        _sin_triggers_ni_vistas(candidata)
        _soltar_su_candado(candidata)
        _conservar_lo_de_esta_instalacion(base, candidata)
        anterior = None
        if presencia.is_file(base) and base.stat().st_size > 0:
            anterior = backup_copy(base, settings.backups_path, stamp, "pre_restore")
        restore_copy(candidata, base)
    except (BackupNotFound, BackupUnusable, OSError, sqlite3.Error) as error:
        motivo = (
            f"{nombre} is no longer in the backups folder"
            if isinstance(error, BackupNotFound)
            else str(error)
        )
        log.error("The restore of %s failed, nothing changed: %s", nombre, motivo)
        _anotar({"backup": nombre, "error": motivo})
        return None
    finally:
        candidata.unlink(missing_ok=True)
    log.warning(
        "The database was restored from %s; the one it replaced is %s",
        nombre,
        anterior.name if anterior else "none",
    )
    _anotar({"backup": nombre, "previous": anterior.name if anterior else ""})
    return anterior


def undo(anterior: Path, motivo: str) -> None:
    from app.db.migraciones import restore_copy

    restore_copy(anterior, get_settings().database_path)
    log.error("The restored database could not be opened, so %s is back", anterior.name)
    try:
        previo = json.loads(_resultado().read_text())
    except (OSError, ValueError):
        previo = {}
    _anotar(
        {
            "backup": str(previo.get("backup", "")),
            "error": f"the restored database could not be opened ({motivo}); the previous one is back",
        }
    )


def take_outcome() -> dict[str, str] | None:
    ruta = _resultado()
    try:
        datos = json.loads(ruta.read_text())
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        log.error("The outcome of the restore cannot be read: %s", error)
        datos = None
    ruta.unlink(missing_ok=True)
    return datos if isinstance(datos, dict) else None


def _para_la_pagina(resultado: dict[str, str]) -> dict[str, str | None]:
    nombre = str(resultado.get("backup", ""))
    leido = _leer(nombre, 0)
    return {
        "backup": nombre,
        "created": leido.created.isoformat() if leido and leido.created else None,
        "previous": resultado.get("previous") or None,
        "error": resultado.get("error") or None,
    }


def last_restore() -> dict[str, str | None] | None:
    return _DE_ESTE_ARRANQUE


async def report_outcome() -> None:
    from app.db.enums import ActionType, MessageLevel
    from app.db.session import session_scope
    from app.services.historial import record_action
    from app.services.mensajes import clear_message, raise_message

    global _DE_ESTE_ARRANQUE
    resultado = take_outcome()
    if resultado is None:
        return
    _DE_ESTE_ARRANQUE = _para_la_pagina(resultado)
    async with session_scope() as session:
        if "error" in resultado:
            await clear_message(session, MESSAGE_BACKUP_RESTORED)
            await raise_message(
                session,
                MESSAGE_BACKUP_RESTORE_FAILED,
                level=MessageLevel.ERROR,
                detail=resultado,
            )
            return
        await clear_message(session, MESSAGE_BACKUP_RESTORE_FAILED)
        await raise_message(
            session, MESSAGE_BACKUP_RESTORED, level=MessageLevel.INFO, detail=resultado
        )
        await record_action(session, ActionType.BACKUP_RESTORED, detail=resultado)
