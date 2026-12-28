from __future__ import annotations
from app.clients.lrclib import lrclib_seconds
from app.core.settings_store import get_app_settings
from app.db.enums import VersionDoubt
from app.services.lrc import parse_lrc


def version_doubt(
    synced: str | None,
    audio_s: float | None,
    entry_s: float | None,
    *,
    duration_suspect: bool = False,
) -> VersionDoubt | None:
    if not synced or not audio_s or duration_suspect:
        return None
    ultima = parse_lrc(synced).last_sung_s
    if runs_past(ultima, audio_s):
        return VersionDoubt.OTHER_VERSION
    if entry_s is not None and length_differs(entry_s, audio_s):
        return VersionDoubt.OTHER_VERSION
    if ends_early(ultima, audio_s):
        return VersionDoubt.ENDS_EARLY
    return None


def length_differs(entry_s: float, audio_s: float) -> bool:
    tolerancia = get_app_settings().lyrics_reuse_tolerance_s
    return abs(entry_s - lrclib_seconds(audio_s)) > tolerancia


def runs_past(last_sung_s: float | None, audio_s: float | None) -> bool:
    if last_sung_s is None or not audio_s:
        return False
    return last_sung_s > audio_s + get_app_settings().lyrics_reuse_tolerance_s


def ends_early(last_sung_s: float | None, audio_s: float | None) -> bool:
    if last_sung_s is None or not audio_s:
        return False
    return last_sung_s < audio_s * get_app_settings().lyrics_ends_early_pct / 100
