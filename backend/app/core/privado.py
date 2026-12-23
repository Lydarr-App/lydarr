from __future__ import annotations
import os
from pathlib import Path
from app.core.registro import get_logger

log = get_logger("Backup")
MODO = 384
SIDECARS = ("-wal", "-shm", "-journal")
BACKUP_PREFIX = "lydarr_"
_PATRONES = (f"{BACKUP_PREFIX}*", f".{BACKUP_PREFIX}*")


def nuevo_privado(ruta: Path) -> None:
    ruta.unlink(missing_ok=True)
    os.close(os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, MODO))


def _privatiza(ruta: Path) -> bool:
    try:
        if ruta.is_symlink():
            return False
        if os.stat(ruta).st_mode & 4095 == MODO:
            return False
        os.chmod(ruta, MODO)
    except FileNotFoundError:
        return False
    except OSError as error:
        log.warning("Could not make %s private: %s", ruta, error)
        return False
    return True


def privatiza_config_xml(ruta: Path) -> bool:
    corregido = _privatiza(ruta)
    if corregido:
        log.info("Made %s readable by its owner only", ruta.name)
    return corregido


def privatiza_base(base: Path) -> int:
    corregidos = sum(
        (
            _privatiza(ruta)
            for ruta in (base, *(Path(f"{base}{sufijo}") for sufijo in SIDECARS))
        )
    )
    if corregidos:
        log.info(
            "Made the database readable by its owner only (%d file(s))", corregidos
        )
    return corregidos


def privatiza_respaldos(carpeta: Path) -> int:
    corregidos = sum(
        (_privatiza(ruta) for patron in _PATRONES for ruta in carpeta.glob(patron))
    )
    if corregidos:
        log.info("Made %d backup(s) readable by their owner only", corregidos)
    return corregidos
