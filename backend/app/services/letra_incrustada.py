from __future__ import annotations
import re
from app.core.settings_store import get_app_settings

LYRICS_KEYS = frozenset({"lyrics", "unsyncedlyrics", "uslt"})
_ID3_LYRICS = re.compile("lyrics-(?:.*-)?[a-z]{0,3}", re.S)
_URL = re.compile(
    "(?:https?://|www\\.)\\S+|\\b[a-z0-9-]{1,63}(?:\\.[a-z0-9-]{1,63}){1,8}/\\S*", re.I
)


def shown_by_players(key: str) -> bool:
    clave = key.lower()
    return clave in LYRICS_KEYS or _ID3_LYRICS.fullmatch(clave) is not None


def is_lyrics_key(key: str) -> bool:
    clave = key.strip().rstrip(":").strip().lower()
    return shown_by_players(clave)


def too_big(text: str) -> bool:
    return (
        len(text.encode("utf-8", "replace")) > get_app_settings().lrc_max_size_kb * 1024
    )


def is_junk(text: str | None) -> bool:
    if not text:
        return True
    if too_big(text):
        return True
    if _URL.search(text):
        return True
    visibles = len(re.sub("\\s", "", text))
    return visibles < get_app_settings().embedded_lyrics_min_chars
