from __future__ import annotations
import sqlite3
from contextlib import closing
from app.core.settings_store import get_app_settings, is_configured
from app.db.enums import RunStatus
from app.services.rutas import touches_lydarr_data

NEEDS_LIDARR = "lidarr"
NEEDS_MUSIC = "music"


def pending() -> list[str]:
    if not is_configured():
        return [NEEDS_LIDARR]
    if not _hay_raiz_resuelta():
        return [NEEDS_MUSIC]
    return []


def _hay_raiz_resuelta() -> bool:
    from app.core.config import get_settings

    try:
        uri = f"{get_settings().database_path.resolve().as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as conexion:
            filas = conexion.execute(
                "SELECT path FROM lidarr_root_folders WHERE path IS NOT NULL"
            ).fetchall()
    except sqlite3.Error:
        return False
    return any((not touches_lydarr_data(ruta) for (ruta,) in filas))


def waiting_for(needs: str | None) -> str | None:
    if needs is None:
        return None
    falta = pending()
    if NEEDS_LIDARR in falta:
        return NEEDS_LIDARR
    if needs == NEEDS_MUSIC and NEEDS_MUSIC in falta:
        return NEEDS_MUSIC
    return None


def first_step() -> int | None:
    falta = pending()
    if NEEDS_LIDARR in falta:
        return 1
    if NEEDS_MUSIC in falta:
        return 2
    if not get_app_settings().find_lyrics_decided:
        return 5
    return None


def status() -> dict[str, object]:
    settings = get_app_settings()
    return {
        "pending": pending(),
        "closed": settings.setup_closed,
        "find_lyrics_decided": settings.find_lyrics_decided,
        "first_step": first_step(),
    }


def first_pass_done() -> bool:
    if pending():
        return False
    from app.core.config import get_settings

    try:
        uri = f"{get_settings().database_path.resolve().as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as conexion:
            fila = conexion.execute(
                "SELECT last_finished_at, last_status FROM tasks WHERE name = ?",
                (_ESCANEO,),
            ).fetchone()
    except sqlite3.Error:
        return False
    return fila is not None and fila[0] is not None and (fila[1] in _PASADA_HECHA)


_ESCANEO = "scan_library"
_PASADA_HECHA = frozenset({RunStatus.COMPLETE.value, RunStatus.INCOMPLETE.value})
