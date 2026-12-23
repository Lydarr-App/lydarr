from __future__ import annotations
import asyncio
import ipaddress
import json
import os
import re
import sqlite3
import unicodedata
from collections.abc import Mapping
from contextlib import closing
from dataclasses import dataclass, field, fields, replace
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Literal, get_args, get_origin, get_type_hints
from urllib.parse import urlsplit
from sqlalchemy import select
from app.core.config import UPDATE_CHECK_URL_DEFAULT
from app.db.models import Setting
from app.services import presencia

Accent = Literal["turquoise", "coral"]
SENSITIVE_KEYS: frozenset[str] = frozenset(
    {
        "lidarr_api_key",
        "plex_token",
        "api_key",
        "webhook_token",
        "auth_password_hash",
        "auth_secret",
    }
)
MASKED_IN_API: frozenset[str] = frozenset({"auth_password_hash", "auth_secret"})


@dataclass(frozen=True, slots=True)
class AppSettings:
    lidarr_url: str = ""
    lidarr_api_key: str = field(default="", repr=False)
    lidarr_timeout_s: float = 30.0
    lidarr_retries: int = 3
    lidarr_retry_backoff_s: float = 1.0
    sync_incomplete_red_after_h: int = 24
    lidarr_probe_timeout_s: float = 5.0
    lidarr_probe_interval_s: int = 60
    disk_space_timeout_s: float = 10.0
    shutdown_grace_s: float = 5.0
    startup_task_delay_s: int = 60
    path_mappings: tuple[tuple[str, str], ...] = ()
    audio_extensions: tuple[str, ...] = (
        "flac",
        "mp3",
        "m4a",
        "ogg",
        "opus",
        "wav",
        "wma",
        "aac",
        "aiff",
        "aif",
        "aifc",
        "wave",
        "ape",
        "wv",
        "dsf",
        "dff",
    )
    excluded_folders: tuple[str, ...] = ("lost+found", "@eaDir", ".stfolder")
    hygiene_kept_names: tuple[str, ...] = ()
    missing_files_alarm_pct: float = 10.0
    missing_scans_before_recycle: int = 2
    root_probe_attempts: int = 3
    root_probe_delay_s: float = 10.0
    own_root_folders: tuple[str, ...] = ()
    reconcile_freshness_hours: int = 24
    catalog_shrink_confirm_pct: float = 50.0
    catalog_shrink_grace_hours: int = 24
    path_migration_confirm_pct: float = 25.0
    ffmpeg_path: str = "ffmpeg"
    ffprobe_path: str = "ffprobe"
    ffprobe_timeout_s: int = 30
    audio_hash_timeout_s: int = 600
    cover_max_size_kb: int = 10240
    cover_extract_timeout_s: int = 30
    tags_max_count: int = 200
    tag_value_max_chars: int = 4000
    mtime_tolerance_s: float = 1.0
    transcode_opus_max_kbps: int = 160
    transcode_max_copies: int = 5
    transcode_timeout_s: int = 600
    transcode_lease_s: int = 900
    lrclib_base_url: str = "https://lrclib.net"
    lrclib_mirrors: tuple[str, ...] = ()
    lrclib_request_delay_ms: int = 300
    lrclib_timeout_s: float = 45.0
    lrclib_connect_timeout_s: float = 10.0
    lrclib_retries: int = 3
    lrclib_retry_backoff_s: float = 2.0
    lrclib_max_retry_after_s: float = 300.0
    circuit_failure_threshold: int = 5
    circuit_probe_interval_s: float = 60.0
    lidarr_circuit_failure_threshold: int = 2
    scan_workers: int = 4
    scan_commit_batch_size: int = 200
    scan_cron: str = "0 3 * * *"
    lyrics_reuse_tolerance_s: float = 2.0
    lyrics_ends_early_pct: int = 30
    catalog_duration_tolerance_s: float = 2.0
    lrc_duration_tolerance_s: float = 5.0
    lrc_max_lines_per_minute: float = 60.0
    lrc_max_size_kb: int = 512
    external_edit_policy: Literal["protect", "sync"] = "protect"
    lrc_by_tag: str = ""
    embedded_lyrics: Literal["keep", "remove", "replace"] = "keep"
    embedded_lyrics_min_chars: int = 30
    recycle_folder_name: str = ".lydarr-recycle"
    recycle_enabled: bool = True
    discarded_notice_days: int = 30
    recycle_retention_days: int = 7
    remove_empty_folders: bool = False
    setup_closed: bool = False
    find_lyrics_decided: bool = False
    max_request_body_kb: int = 1024
    lyric_max_size_kb: int = 16
    lrclib_name_max_chars: int = 1024
    title_similarity_threshold: float = 0.9
    title_min_length_for_similarity: int = 10
    artist_min_match_length: int = 4
    lyrics_enabled_stages: tuple[int, ...] = (1, 2, 3)
    skip_when_lrc_exists: bool = True
    search_own_collection: bool = False
    lyrics_retry_days: int = 7
    upgrade_plain_to_synced: bool = True
    plain_upgrade_retry_days: int = 30
    artist_aliases_max: int = 10
    alias_hint_min_songs: int = 3
    alias_hint_min_pct: int = 20
    alias_lookup_songs_max: int = 20
    medley_markers: tuple[str, ...] = ("medley", " / ", " + ")
    lyric_filler_words: tuple[str, ...] = ("instrumental",)
    lidarr_sync_interval_s: int = 3600
    lock_heartbeat_seconds: int = 300
    task_lock_timeout_hours: int = 6
    task_retry_delay_s: int = 60
    task_slow_warn_factor: float = 2.0
    task_slow_error_factor: float = 4.0
    task_slow_min_reference_s: int = 30
    disabled_tasks: tuple[str, ...] = ()
    log_level_previous: str = ""
    log_level_expires_at: str = ""
    backup_cron: str = "0 1 * * *"
    reconcile_cron: str = "0 4 * * *"
    decataloged_cron: str = "25 4 * * *"
    state_reconcile_cron: str = "30 4 * * *"
    write_lyrics_cron: str = "50 4 * * *"
    embedded_lyrics_cron: str = "20 5 * * *"
    coverage_capture_cron: str = "0 5 * * *"
    lyrics_retry_cron: str = "30 5 * * 0"
    cleanup_cron: str = "10 5 * * *"
    clean_recycle_every_days: int = 7
    clean_artwork_every_days: int = 1
    purge_history_every_days: int = 30
    validate_lrc_every_days: int = 7
    orphan_lyrics_every_days: int = 1
    backup_retention_days: int = 14
    history_retention_days: int = 180
    action_log_retention_days: int = 180
    read_messages_retention_days: int = 3
    webhook_runs_retention_days: int = 30
    webhook_window_s: int = 20
    webhook_avalanche_artists: int = 10
    webhook_calm_s: int = 600
    webhook_full_sync_min_interval_s: int = 3600
    accent: Accent = "turquoise"
    time_format: Literal["24h", "12h"] = "24h"
    relative_dates: bool = True
    api_key: str = field(default="", repr=False)
    webhook_token: str = field(default="", repr=False)
    auth_method: Literal["except_local", "always"] = "except_local"
    trusted_hosts: tuple[str, ...] = ()
    local_networks: tuple[str, ...] = ()
    auth_username: str = ""
    auth_password_hash: str = field(default="", repr=False)
    auth_secret: str = field(default="", repr=False)
    auth_session_hours: int = 24
    lrclib_api_requires_key: bool = True
    lrclib_api_forwards: bool = False
    page_size_default: int = 50
    artists_page_size: int = 200
    page_size_max: int = 200
    log_level: str = "info"
    log_max_bytes: int = 5 * 1024 * 1024
    log_backup_count: int = 10
    log_to_console: bool = True
    log_page_size: int = 500
    port: int = 8585
    bind_address: str = "*"
    url_base: str = ""
    instance_name: str = "Lydarr"
    verify_certificates: bool = True
    outbound_proxy: str = ""
    update_check_url: str = UPDATE_CHECK_URL_DEFAULT
    update_check_cron: str = "0 8 * * *"
    update_check_min_interval_s: int = 300
    plex_url: str = ""
    plex_token: str = field(default="", repr=False)
    plex_enabled: bool = False
    plex_section_id: str = ""
    plex_path_mappings: tuple[tuple[str, str], ...] = ()
    plex_timeout_s: float = 15.0
    plex_request_delay_ms: int = 500
    plex_notify_cron: str = "20 * * * *"


_DEFAULTS = AppSettings()
LOCK_TIMEOUT_MAX_HOURS = 24
_cache: AppSettings | None = None
_FIELD_NAMES: frozenset[str] = frozenset((item.name for item in fields(AppSettings)))
_OPCIONES: dict[str, frozenset[str]] = {
    nombre: frozenset(get_args(tipo))
    for nombre, tipo in get_type_hints(AppSettings).items()
    if get_origin(tipo) is Literal
}


def get_app_settings() -> AppSettings:
    return _cache if _cache is not None else _DEFAULTS


def is_configured(settings: AppSettings | None = None) -> bool:
    current = settings or get_app_settings()
    return bool(current.lidarr_url.strip() and current.lidarr_api_key.strip())


def reset_app_settings_cache() -> None:
    global _cache, _HOST, _BIND_FELL_BACK
    _cache = None
    _HOST = None
    _BIND_FELL_BACK = None
    _SEED_WIDENED_ACCESS.clear()


async def load_app_settings(session: Any) -> AppSettings:
    global _cache
    stored = {
        row.key: row.value
        for row in await session.scalars(select(Setting))
        if row.key in _FIELD_NAMES
    }
    _cache = _build(stored)
    return _cache


_TEXTO_DE_CONFIG_XML = frozenset({"instance_name", "url_base", "bind_address"})
_NO_CABE_EN_XML = frozenset({"Cc", "Cs"})


def _normalize(name: str, value: Any) -> Any:
    if name in _OPCIONES and isinstance(value, str):
        return value.strip().lower()
    if name in _URLS and isinstance(value, str):
        return value.strip().rstrip("/")
    if name == "hygiene_kept_names" and isinstance(value, (list, tuple)):
        limpios = (
            item.strip().lower() if isinstance(item, str) else item for item in value
        )
        return list(dict.fromkeys((item for item in limpios if item != "")))
    if name == "audio_extensions" and isinstance(value, (str, list, tuple)):
        partes = value.split(",") if isinstance(value, str) else value
        limpias = (str(parte).strip().lower().lstrip(".") for parte in partes)
        return list(dict.fromkeys((parte for parte in limpias if parte)))
    if name == "trusted_hosts" and isinstance(value, (str, list, tuple)):
        partes = re.split("[,;]", value) if isinstance(value, str) else value
        limpias = (
            parte.strip() if isinstance(parte, str) else parte for parte in partes
        )
        return list(dict.fromkeys((parte for parte in limpias if parte != "")))
    if name == "lrclib_mirrors" and isinstance(value, (list, tuple)):
        return [
            item.strip().rstrip("/") if isinstance(item, str) else item
            for item in value
        ]
    if name in _TEXTO_DE_CONFIG_XML and isinstance(value, str):
        return value.strip()
    if name == "local_networks" and isinstance(value, (str, list, tuple)):
        from app.core.red import network_list

        return network_list(value)
    if name not in ("log_level", "log_level_previous"):
        return value
    from app.core.registro import LEVELS

    texto = str(value).strip().lower()
    canonicos = {"warning": "warn", "fatal": "error", "critical": "error"}
    return canonicos.get(texto, texto) if texto in LEVELS else value


def scans_to_confirm_absence() -> int:
    return max(1, get_app_settings().missing_scans_before_recycle)


_CADA_PASADA_DE_CHECK = "1 means every pass of Check and import lyric files"


def folder_name_problem(value: Any) -> str | None:
    if not isinstance(value, str):
        return "must be text"
    limpio = value.strip().strip("/\\")
    if not limpio or limpio in {".", ".."}:
        return "cannot be empty, '.' or '..'"
    if "/" in limpio or "\\" in limpio or "\x00" in limpio:
        return "must be a single folder name, without / or \\"
    return None


MAX_KEPT_NAMES = 500
_MAX_FILE_NAME = 255


def kept_names_problem(value: Any) -> str | None:
    if not isinstance(value, (list, tuple)):
        return "must be a list of file names"
    if len(value) > MAX_KEPT_NAMES:
        return f"keeps at most {MAX_KEPT_NAMES} names, and this has {len(value)}"
    for nombre in value:
        if not isinstance(nombre, str):
            return "every name must be text"
        if nombre in {"", ".", ".."}:
            return "a name cannot be empty, '.' or '..'"
        if len(nombre) > _MAX_FILE_NAME:
            return f"a name is at most {_MAX_FILE_NAME} characters long"
        if (
            "/" in nombre
            or "\\" in nombre
            or any((unicodedata.category(c) in _NO_CABE_EN_XML for c in nombre))
        ):
            return "every name must be a single file name, without / or \\ and without control characters"
    return None


_TRAMO_DE_URL = re.compile("[A-Za-z0-9._~-]+")


def url_base_problem(value: Any) -> str | None:
    if not isinstance(value, str):
        return "must be text"
    limpio = mounted_url_base(value)
    if not limpio:
        return None
    for tramo in limpio[1:].split("/"):
        if tramo in {"", ".", ".."} or not _TRAMO_DE_URL.fullmatch(tramo):
            return "must be path segments with letters, digits, '.', '_', '~' or '-'"
    return None


def mounted_url_base(value: str) -> str:
    limpio = value.strip().strip("/")
    return f"/{limpio}" if limpio else ""


LYRICS_STAGES = (1, 2, 3, 4)
_RANGES: dict[str, tuple[float, float, str | tuple[str | None, str | None] | None]] = {
    "clean_recycle_every_days": (1, 365, "1 means every pass of Clean up"),
    "clean_artwork_every_days": (1, 365, "1 means every pass of Clean up"),
    "purge_history_every_days": (1, 365, "1 means every pass of Clean up"),
    "validate_lrc_every_days": (1, 365, _CADA_PASADA_DE_CHECK),
    "orphan_lyrics_every_days": (1, 365, _CADA_PASADA_DE_CHECK),
    "lidarr_timeout_s": (1, 600, None),
    "plex_timeout_s": (1, 120, None),
    "plex_request_delay_ms": (0, 10000, None),
    "lidarr_retries": (0, 10, None),
    "lidarr_retry_backoff_s": (0, 60, None),
    "sync_incomplete_red_after_h": (
        1,
        720,
        "the sync runs every hour, so less than one hour would turn it red at once",
    ),
    "lidarr_probe_timeout_s": (0.5, 60, None),
    "lidarr_probe_interval_s": (10, 3600, None),
    "disk_space_timeout_s": (1, 120, None),
    "transcode_opus_max_kbps": (
        32,
        512,
        "Opus below 32 kbps loses what you need to judge a version, and 512 is its top",
    ),
    "transcode_max_copies": (1, 50, None),
    "transcode_timeout_s": (
        30,
        7200,
        "a one-hour WMA mix takes about a minute; under 30 seconds cuts normal tracks",
    ),
    "transcode_lease_s": (
        60,
        86400,
        "the player renews it every half minute, so less than a minute can delete a copy in use",
    ),
    "shutdown_grace_s": (
        0.5,
        9,
        "it has to fit in the 10 seconds docker stop gives before it kills Lydarr",
    ),
    "startup_task_delay_s": (5, 3600, None),
    "update_check_min_interval_s": (
        60,
        86400,
        "GitHub allows 60 requests an hour from one address without signing in, shared with everything else on it",
    ),
    "missing_files_alarm_pct": (0, 100, None),
    "missing_scans_before_recycle": (
        1,
        10,
        "What confirms an absence is looking again, so it is counted in scans.",
    ),
    "root_probe_attempts": (1, 10, None),
    "root_probe_delay_s": (0, 120, None),
    "reconcile_freshness_hours": (1, 8760, None),
    "catalog_shrink_confirm_pct": (
        0,
        99.9,
        "At 100 no shrink can ever exceed it, which silently turns the guard off.",
    ),
    "catalog_shrink_grace_hours": (
        1,
        8760,
        "It is what tells a Lidarr that is still importing from a real deletion.",
    ),
    "path_migration_confirm_pct": (0, 100, None),
    "ffprobe_timeout_s": (1, 600, None),
    "cover_max_size_kb": (
        1,
        65536,
        "High-resolution embedded covers often pass 4 MB. Below that, covers start being dropped.",
    ),
    "cover_extract_timeout_s": (1, 600, None),
    "tags_max_count": (
        1,
        10000,
        "Files carry 29 tags on average and 43 at most, measured on a real library.",
    ),
    "tag_value_max_chars": (
        1,
        1000000,
        "A tag value is 9 characters on average, but embedded lyrics reach a few thousand. Below that, they get cut.",
    ),
    "audio_hash_timeout_s": (30, 3600, None),
    "mtime_tolerance_s": (0, 60, None),
    "lrclib_request_delay_ms": (
        200,
        10000,
        "LRCLIB sets the floor, not Lydarr: below it risks being blocked.",
    ),
    "lrclib_timeout_s": (1, 300, None),
    "lrclib_connect_timeout_s": (1, 120, None),
    "lrclib_retries": (0, 10, None),
    "lrclib_retry_backoff_s": (0, 60, None),
    "lrclib_max_retry_after_s": (1, 3600, None),
    "circuit_failure_threshold": (1, 100, None),
    "circuit_probe_interval_s": (5, 3600, None),
    "lidarr_circuit_failure_threshold": (1, 100, None),
    "scan_workers": (
        1,
        8,
        "More readers saturate a network share instead of speeding it up.",
    ),
    "scan_commit_batch_size": (1, 10000, None),
    "lyrics_reuse_tolerance_s": (
        0,
        30,
        (None, "Beyond that it is not the same version of the song any more."),
    ),
    "lyrics_ends_early_pct": (
        0,
        90,
        (None, "Above that, complete lyrics would be flagged too."),
    ),
    "catalog_duration_tolerance_s": (
        0,
        120,
        (None, "In compilations Lidarr's value differed by up to 100 seconds."),
    ),
    "lrc_duration_tolerance_s": (0, 120, None),
    "lrc_max_lines_per_minute": (1, 1000, None),
    "embedded_lyrics_min_chars": (
        1,
        1000,
        "Above a few hundred, real short lyrics would be taken for junk and removed.",
    ),
    "artist_aliases_max": (
        1,
        100,
        "Each alias repeats the search for every song of that artist without lyrics.",
    ),
    "alias_hint_min_songs": (
        2,
        1000,
        ("A name has to repeat in two songs to be suggested.", None),
    ),
    "alias_hint_min_pct": (0, 100, None),
    "alias_lookup_songs_max": (
        2,
        100,
        (
            "A name has to repeat in two songs to be suggested.",
            "Each song is one request to every LRCLIB server.",
        ),
    ),
    "lrc_max_size_kb": (
        1,
        10240,
        "At 0 every .lrc is rejected and lyric reading turns off without saying so.",
    ),
    "recycle_retention_days": (
        1,
        3650,
        (
            "At zero everything you set aside would be deleted on the next run.",
            "Beyond that nothing would ever be cleaned up.",
        ),
    ),
    "discarded_notice_days": (
        1,
        3650,
        (
            "At zero every file is overdue the moment you set it aside.",
            "Beyond that the notice never comes.",
        ),
    ),
    "title_similarity_threshold": (0, 1, None),
    "title_min_length_for_similarity": (1, 100, None),
    "artist_min_match_length": (1, 50, None),
    "lyrics_retry_days": (1, 365, None),
    "plain_upgrade_retry_days": (1, 365, None),
    "lidarr_sync_interval_s": (60, 86400, "Under a minute is hammering Lidarr."),
    "lock_heartbeat_seconds": (
        10,
        3600,
        "A shorter one writes to the database continuously for as long as a run lasts.",
    ),
    "task_lock_timeout_hours": (
        1,
        24,
        (
            "It is the only thing that stops the same task running twice at once.",
            "The interface waits three times this and caps at 72 hours, so a longer one leaves the client giving up before the server does.",
        ),
    ),
    "task_retry_delay_s": (
        5,
        3600,
        "A shorter delay polls the database in a tight loop for its whole window.",
    ),
    "task_slow_warn_factor": (
        1.01,
        100,
        "It is a multiple of the usual run time, so 1 would flag every normal run.",
    ),
    "task_slow_error_factor": (
        1.01,
        100,
        "It is a multiple of the usual run time, so 1 would flag every normal run.",
    ),
    "task_slow_min_reference_s": (
        1,
        3600,
        "Below it a run that did nothing becomes the yardstick, and the next real one looks thousands of times slower.",
    ),
    "backup_retention_days": (1, 3650, None),
    "history_retention_days": (1, 3650, None),
    "action_log_retention_days": (1, 3650, None),
    "read_messages_retention_days": (1, 3650, None),
    "webhook_runs_retention_days": (1, 3650, None),
    "webhook_window_s": (
        5,
        3600,
        "Lidarr sends one event per file, so less than a few seconds would split one import into many passes.",
    ),
    "webhook_avalanche_artists": (2, 10000, None),
    "webhook_calm_s": (30, 86400, None),
    "webhook_full_sync_min_interval_s": (
        300,
        86400,
        "It is the only cap on full syncs that an event can start.",
    ),
    "auth_session_hours": (1, 8760, None),
    "page_size_default": (1, 1000, None),
    "artists_page_size": (1, 1000, None),
    "page_size_max": (
        1,
        1000,
        "A larger page is a query that takes the interface down with it.",
    ),
    "log_max_bytes": (1048576, 524288000, None),
    "log_backup_count": (1, 100, None),
    "log_page_size": (1, 5000, None),
    "lyric_max_size_kb": (1, 1024, "A lyric larger than this is not a lyric."),
    "lrclib_name_max_chars": (
        64,
        65536,
        "A name longer than this is not a song, artist or album name.",
    ),
    "max_request_body_kb": (
        16,
        102400,
        "At 0 every request with a body is refused and the API goes silent.",
    ),
    "port": (1, 65535, "TCP has no other ports."),
}


def _is_filesystem_root(path: str) -> bool:
    limpia = path.strip()
    return not limpia or (
        limpia.startswith("/") and len(PurePosixPath(limpia).parts) == 1
    )


_RUTA_WINDOWS = re.compile("^(?:[A-Za-z]:[\\\\/]|\\\\\\\\[^\\\\/]+[\\\\/][^\\\\/]+)")


def is_windows_path(path: str) -> bool:
    return _RUTA_WINDOWS.match(path.strip()) is not None


def windows_path_problem(path: str, etiqueta: str, *, tope: int = 1024) -> str | None:
    if "\x00" in path:
        return f"The {etiqueta} contains a null byte."
    if len(path) > tope:
        return f"That {etiqueta} is {len(path)} characters long. The most is {tope}."
    partes = PureWindowsPath(path.strip()).parts
    if ".." in partes:
        return f"The {etiqueta} cannot contain '..'. Write the real path instead."
    if len(partes) <= 1:
        return f"A whole drive cannot be used as a {etiqueta}: that would put no limit on it at all. Use the actual folder."
    return None


def path_problem(path: str, etiqueta: str = "path", *, tope: int = 1024) -> str | None:
    if not path.strip():
        return f"The {etiqueta} cannot be empty."
    if "\x00" in path:
        return f"The {etiqueta} contains a null byte."
    try:
        path.encode()
    except UnicodeEncodeError:
        return f"The {etiqueta} contains characters that are not valid text."
    if len(path) > tope:
        return f"That {etiqueta} is {len(path)} characters long. The most is {tope}."
    if not path.startswith("/"):
        return f"The {etiqueta} must be absolute, starting with a slash."
    if ".." in PurePosixPath(path).parts:
        return f"The {etiqueta} cannot contain '..'. Write the real path instead."
    if _is_filesystem_root(path):
        return f"The filesystem root cannot be used as a {etiqueta}: that would put no limit on it at all. Use the actual folder."
    return None


def _fuera_de_rango(
    name: str,
    valor: float,
    minimo: float,
    maximo: float,
    porque: str | tuple[str | None, str | None] | None = None,
) -> str:

    def limpio(x: float) -> str:
        return str(int(x)) if float(x).is_integer() else str(x)

    motivo = f"{name} is {limpio(valor)}, which is outside {limpio(minimo)} to {limpio(maximo)}."
    if isinstance(porque, tuple):
        porque = porque[0] if valor < minimo else porque[1]
    return f"{motivo} {porque}" if porque else motivo


_TEXTO_DE_UNA_LINEA = frozenset({"lrc_by_tag"})
_URLS = frozenset({"lidarr_url", "lrclib_base_url", "plex_url", "outbound_proxy"})
_URLS_VACIAS_ADMITIDAS = frozenset({"lidarr_url", "plex_url", "outbound_proxy"})
_URL_MAX = 2048
URL_FIELDS: frozenset[str] = _URLS | {"lrclib_mirrors"}
_PAGE_FIELDS = frozenset({"page_size_default", "artists_page_size", "page_size_max"})
LRCLIB_OFFICIAL_DOMAIN = "lrclib.net"
LRCLIB_MIRRORS_MAX = 2


def is_official_lrclib(url: str) -> bool:
    try:
        partes = urlsplit(url)
    except ValueError:
        return False
    return partes.scheme == "https" and _host_oficial(url)


def _host_oficial(url: str) -> bool:
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return False
    return host == LRCLIB_OFFICIAL_DOMAIN or host.endswith(f".{LRCLIB_OFFICIAL_DOMAIN}")


def _clave_de_servidor(url: str) -> str:
    partes = urlsplit(url)
    return f"{partes.scheme.lower()}://{partes.netloc.lower()}{partes.path.rstrip('/')}"


def _mirrors_problem(espejos: Any) -> str | None:
    if not isinstance(espejos, (list, tuple)):
        return "lrclib_mirrors must be a list of addresses."
    if len(espejos) > LRCLIB_MIRRORS_MAX:
        return (
            f"At most {LRCLIB_MIRRORS_MAX} servers of your own fit before lrclib.net."
        )
    vistos: dict[str, int] = {}
    for numero, espejo in enumerate(espejos, start=1):
        if not isinstance(espejo, str) or not espejo.strip():
            return f"Server {numero} is empty."
        problema = _url_problem(f"Server {numero}", espejo)
        if problema is not None:
            return problema
        clave = _clave_de_servidor(espejo)
        if clave in vistos:
            return f"Server {numero} repeats server {vistos[clave]}."
        vistos[clave] = numero
    return None


def lrclib_servers_problem(espejos: Any, oficial: Any) -> str | None:
    if not isinstance(oficial, str) or not is_official_lrclib(oficial):
        return "The last server must be https://lrclib.net or one of its mirrors, like https://mirror.lrclib.net: it is the one always up to date. Your own copy goes before it."
    problema = _mirrors_problem(espejos)
    if problema is not None:
        return problema
    for numero, espejo in enumerate(espejos, start=1):
        if _host_oficial(espejo):
            return (
                f"Server {numero} repeats the official server, which always goes last."
            )
    return None


def lrclib_servers_after(
    changes: Mapping[str, Any],
) -> tuple[tuple[str, ...], str | None]:
    resultante = replace(
        get_app_settings(),
        **{
            key: _coerce(_normalize(key, changes[key]), getattr(_DEFAULTS, key))
            for key in _LRCLIB_FIELDS & set(changes)
        },
    )
    problema = lrclib_servers_problem(
        resultante.lrclib_mirrors, resultante.lrclib_base_url
    )
    return (lrclib_servers(resultante), problema)


def lrclib_servers(settings: AppSettings | None = None) -> tuple[str, ...]:
    ajustes = settings or get_app_settings()
    return (*ajustes.lrclib_mirrors, ajustes.lrclib_base_url)


_TEXTO_DE_UNA_LINEA_MAX = 200


def _url_problem(name: str, value: Any) -> str | None:
    if not isinstance(value, str):
        return f"{name} must be text."
    if not value:
        return None if name in _URLS_VACIAS_ADMITIDAS else f"{name} cannot be empty."
    if len(value) > _URL_MAX:
        return f"{name} is longer than {_URL_MAX} characters."
    if not value.isprintable() or any((c.isspace() for c in value)):
        return f"{name} cannot contain spaces or line breaks."
    try:
        partes = urlsplit(value)
        _ = partes.port
    except ValueError:
        return f"{name} is not a valid URL."
    if partes.scheme not in ("http", "https") or not partes.hostname:
        return f"{name} must start with http:// or https:// and name a host, like http://192.168.1.10:3300."
    if "?" in value or "#" in value:
        return f"{name} cannot carry a query (?) or a fragment (#)."
    return None


_DEL_CONTENEDOR: frozenset[str] = frozenset(
    {"ffmpeg_path", "ffprobe_path", "update_check_url"}
)
HOST_FIELDS: frozenset[str] = frozenset(
    {
        "port",
        "bind_address",
        "url_base",
        "api_key",
        "instance_name",
        "log_level",
        "auth_method",
        "local_networks",
        "trusted_hosts",
    }
)
_SOLO_SU_ENDPOINT: frozenset[str] = frozenset({"recycle_enabled"})


def setting_problem(name: str, value: Any) -> str | None:
    return _rejected(name, _normalize(name, value))


_ETIQUETA_DNS = re.compile("^[A-Za-z0-9_](?:[A-Za-z0-9_-]{0,61}[A-Za-z0-9_])?$")
_DIRECCIONES_DE_ESCUCHA = frozenset({"0.0.0.0", "[::]", "::"})


def _es_nombre_dns(nombre: str) -> bool:
    etiquetas = nombre.removesuffix(".").split(".")
    return len(nombre) <= 253 and all((_ETIQUETA_DNS.match(e) for e in etiquetas))


def _host_problem(host: Any) -> str | None:
    if not isinstance(host, str):
        return "it has to be text."
    if host in _DIRECCIONES_DE_ESCUCHA:
        return "0.0.0.0 and [::] are listen addresses, not host names. Leave Host names empty to allow any host."
    try:
        ipaddress.ip_address(host.removeprefix("[").removesuffix("]"))
    except ValueError:
        pass
    else:
        return None
    nombre = host[2:] if host.startswith("*.") else host
    if nombre and _es_nombre_dns(nombre):
        return None
    return "it has to be a host name or an IP address, without a protocol or a port. *.example.com allows its subdomains; * alone is not allowed."


MESSAGE_BIND_ADDRESS_FELL_BACK = "bind_address_fell_back"
_BIND_FELL_BACK: str | None = None


def note_bind_fallback(problem: str) -> None:
    global _BIND_FELL_BACK
    _BIND_FELL_BACK = problem


def bind_address_fell_back() -> str | None:
    if _BIND_FELL_BACK is not None:
        return _BIND_FELL_BACK
    host = _HOST
    return None if host is None else host.problem_by_setting.get("bind_address")


def bind_address_at_startup(value: str) -> tuple[str, str | None]:
    problema = bind_address_problem(value)
    if problema is None:
        return (value.strip(), None)
    return (_DEFAULTS.bind_address, problema)


def bind_address_host(value: str) -> str:
    texto = value.strip()
    return "0.0.0.0" if texto == "*" else texto.removeprefix("[").removesuffix("]")


def bind_address_problem(value: Any) -> str | None:
    import socket

    if not isinstance(value, str) or not value.strip():
        return "Bind address has to be * or an IP address of this machine."
    host = bind_address_host(value)
    try:
        direccion = ipaddress.ip_address(host)
    except ValueError:
        return f"Bind address {value.strip()!r} is not an IP address. Use * to listen on every interface, which is what goes inside a container."
    familia = socket.AF_INET6 if direccion.version == 6 else socket.AF_INET
    try:
        with socket.socket(familia, socket.SOCK_STREAM) as prueba:
            prueba.bind((host, 0))
    except OSError:
        return f"Bind address {host} is not an address of this machine, so Lydarr could not listen on it. Inside a container, use *."
    return None


def _rejected(name: str, value: Any) -> str | None:
    if name in _DEL_CONTENEDOR:
        return f"{name} comes from the container ({name.upper()}), so it is not changed here."
    if name in _SOLO_SU_ENDPOINT:
        return f"{name} is changed from Settings › Library › Recycle bin, which says what turning it off deletes."
    rango = _RANGES.get(name)
    if rango is not None:
        try:
            numero = _coerce(value, getattr(_DEFAULTS, name))
        except ValueError as error:
            return f"{name} {error}."
        minimo, maximo, porque = rango
        if not minimo <= numero <= maximo:
            return _fuera_de_rango(name, numero, minimo, maximo, porque)
    if name == "recycle_folder_name" and (problema := folder_name_problem(value)):
        return f"{name} {problema}."
    if name == "url_base" and (problema := url_base_problem(value)):
        return f"{name} {problema}."
    if name == "audio_extensions" and (problema := audio_extensions_problem(value)):
        return f"{name}: {problema}"
    if name == "hygiene_kept_names" and (problema := kept_names_problem(value)):
        return f"{name}: {problema}"
    if (
        name == "instance_name"
        and isinstance(value, str)
        and any((unicodedata.category(c) in _NO_CABE_EN_XML for c in value))
    ):
        return f"{name} cannot contain line breaks or control characters."
    if name == "lyrics_enabled_stages":
        try:
            etapas = _coerce(value, _DEFAULTS.lyrics_enabled_stages)
        except ValueError as error:
            return f"{name} {error}."
        fuera = sorted(set(etapas) - set(LYRICS_STAGES))
        if fuera:
            return f"{name} only takes stages {', '.join(map(str, LYRICS_STAGES))}, not {', '.join(map(str, fuera))}."
    opciones = _OPCIONES.get(name)
    if opciones is not None and (not isinstance(value, str) or value not in opciones):
        return f"{name} must be one of {', '.join(sorted(opciones))}, not {value!r}."
    if name == "disabled_tasks":
        from app.core.planificador import internal_task_names

        try:
            nombres = _coerce(value, ())
        except (TypeError, ValueError):
            nombres = ()
        internas = internal_task_names() & {str(item) for item in nombres if item}
        if internas:
            return f"{', '.join(sorted(internas))} keeps Lydarr running and cannot be turned off."
    if name in {"log_max_bytes", "log_backup_count"}:
        try:
            propio = int(value)
        except (TypeError, ValueError, OverflowError):
            return None
        actuales = get_app_settings()
        otro = (
            actuales.log_backup_count
            if name == "log_max_bytes"
            else actuales.log_max_bytes
        )
        total = propio * otro
        if total > LOG_TOTAL_MAX_BYTES:
            giga = LOG_TOTAL_MAX_BYTES // (1024 * 1024 * 1024)
            return f"{name} would put up to {total // (1024 * 1024 * 1024)} GB of logs in the same volume as the database, and the most is {giga} GB. Lower this or the other log setting."
    if name == "log_level":
        from app.core.registro import LEVELS, SELECTABLE_LEVELS

        if str(value).strip().lower() not in LEVELS:
            return "The log level must be one of: " + ", ".join(SELECTABLE_LEVELS) + "."
        return None
    if name == "log_level_previous":
        from app.core.registro import ELEVATED_LEVELS, LEVELS, SELECTABLE_LEVELS

        if str(value).strip() == "":
            return None
        canonico = _normalize(name, str(value).strip().lower())
        if canonico not in LEVELS or canonico in ELEVATED_LEVELS:
            operativos = [n for n in SELECTABLE_LEVELS if n not in ELEVATED_LEVELS]
            return (
                "The level to go back to must be one of: "
                + ", ".join(operativos)
                + ". It is where the elevated-level deadline ends, so it cannot be a level that is itself watched."
            )
        return None
    if name in {"lidarr_api_key", "api_key", "webhook_token", "plex_token"}:
        texto = str(value)
        if texto and (
            not texto.isascii() or not texto.isprintable() or texto != texto.strip()
        ):
            return "The key must be plain printable ASCII, with no spaces at either end. If you pasted it from a web page or a file it may carry hidden characters or a line break, and a masked value cannot be saved — copy it again from where it came from."
        return None
    if name in _URLS:
        problema = _url_problem(name, value)
        if (
            problema is None
            and name == "lrclib_base_url"
            and (not is_official_lrclib(value))
        ):
            return lrclib_servers_problem((), value)
        return problema
    if name == "local_networks":
        from app.core.red import NetworkError, parse_network

        for red in value if isinstance(value, list | tuple) else [value]:
            if not str(red).strip():
                continue
            try:
                parse_network(str(red))
            except NetworkError as error:
                return f"«{red}» is not a network: {error}. Write it as 10.20.30.0, 10.20.30.0/24 or 10.20.30.0/255.255.255.0."
        return None
    if name == "bind_address":
        return bind_address_problem(value)
    if name == "trusted_hosts":
        for numero, host in enumerate(
            value if isinstance(value, list | tuple) else [value], start=1
        ):
            problema = _host_problem(host)
            if problema is not None:
                return f"Host names, entry {numero}: {problema}"
        return None
    if name == "lrclib_mirrors":
        try:
            espejos = _coerce(value, _DEFAULTS.lrclib_mirrors)
        except ValueError as error:
            return f"lrclib_mirrors {error}."
        return _mirrors_problem(espejos)
    if name in _TEXTO_DE_UNA_LINEA:
        texto = value if isinstance(value, str) else None
        if texto is None:
            return f"{name} must be text."
        if not texto.isprintable():
            return f"{name} must be a single line, with no control characters."
        if len(texto) > _TEXTO_DE_UNA_LINEA_MAX:
            return f"{name} is longer than {_TEXTO_DE_UNA_LINEA_MAX} characters."
    if name == "plex_section_id":
        if not isinstance(value, str) or (
            value and (not (value.isascii() and value.isdigit()))
        ):
            return "The Plex library is chosen by its number, like 2."
        return None
    if name in ("path_mappings", "plex_path_mappings"):
        de, a = (
            ("Lydarr", "Plex") if name == "plex_path_mappings" else ("Lidarr", "Lydarr")
        )
        if not isinstance(value, list | tuple):
            return f"The path mappings must be a list of [{de} path, {a} path] pairs."
        for entrada in value:
            if not isinstance(entrada, list | tuple) or len(entrada) != 2:
                return (
                    f"Each path mapping must be a pair: the {de} path and the {a} path."
                )
            origen, destino = entrada
            if not isinstance(origen, str) or not isinstance(destino, str):
                return "Both halves of a path mapping must be text."
            if _is_filesystem_root(origen):
                return f"A mapping from / would translate every path on the system, not just your library. Use the actual root folder {de} uses."
            lado_de_plex = name == "plex_path_mappings"
            for lado, etiqueta, de_plex in (
                (origen, de, False),
                (destino, a, lado_de_plex),
            ):
                if de_plex and lado == "":
                    continue
                if de_plex and is_windows_path(lado):
                    problema = windows_path_problem(lado, f"{etiqueta} path")
                else:
                    problema = path_problem(lado, f"{etiqueta} path")
                if problema is not None:
                    if de_plex:
                        problema += (
                            " A Plex on Windows takes D:\\Music or \\\\nas\\music."
                        )
                    return problema
        return None
    if name.endswith("_cron"):
        from datetime import datetime
        from apscheduler.triggers.cron import CronTrigger
        from app.core.planificador import internal_schedule_keys

        if name in internal_schedule_keys():
            return f"{name} is the schedule of a task that keeps Lydarr running, and it cannot be changed."
        try:
            trigger = CronTrigger.from_crontab(str(value))
        except (ValueError, TypeError) as error:
            return f"That is not a valid cron expression: {error}"
        if trigger.get_next_fire_time(None, datetime.now(trigger.timezone)) is None:
            return "That schedule never runs: no date matches it."
        return None
    if name == "own_root_folders":
        if isinstance(value, list | tuple) and len(value) > 100:
            return f"That is {len(value)} music folders, which is more than Lydarr will take. If you really have that many, mount them under one folder."
        if not isinstance(value, list | tuple):
            return "Your own music folders must be a list of paths."
        for entrada in value:
            if not isinstance(entrada, str):
                return "Each of your own music folders must be text."
            problema = path_problem(entrada, "music folder")
            if problema is not None:
                return problema
        return None
    return None


def _remember_secrets(changes: Mapping[str, Any]) -> None:
    from app.core.registro import remember_secret

    for key in SENSITIVE_KEYS & set(changes):
        remember_secret(str(changes[key] or ""))


_LRCLIB_FIELDS = frozenset({"lrclib_base_url", "lrclib_mirrors"})
_OWN_FOLDER_FIELDS = frozenset({"own_root_folders", "path_mappings"})


def own_folders_problem(changes: Mapping[str, Any]) -> str | None:
    return own_folders_text_problem(changes) or own_folders_resolved_problem(changes)


def _resultante(changes: Mapping[str, Any]) -> AppSettings | None:
    if not _OWN_FOLDER_FIELDS & set(changes):
        return None
    return replace(
        get_app_settings(),
        **{key: changes[key] for key in _OWN_FOLDER_FIELDS & set(changes)},
    )


def _raices_del_cambio(resultante: AppSettings) -> list[str]:
    return [
        *(
            destino
            for _origen, destino in resultante.path_mappings
            if isinstance(destino, str) and destino.strip()
        ),
        *(c for c in resultante.own_root_folders if isinstance(c, str)),
    ]


def _carpetas_problem(
    resultante: AppSettings, *, resolver: bool
) -> tuple[str, str] | None:
    from app.services.rutas import (
        lydarr_data_within,
        nested_own_folder,
        own_folder_problem,
        unusable_folder_reason,
    )

    def _motivo(carpeta: str, problema: str) -> tuple[str, str]:
        return (carpeta, unusable_folder_reason(carpeta) if resolver else problema)

    for carpeta in resultante.own_root_folders:
        if isinstance(carpeta, str):
            problema = own_folder_problem(carpeta, resultante, resolver=resolver)
            if problema is not None:
                return _motivo(carpeta, problema)
    anidada = nested_own_folder(resultante.own_root_folders, resolver=resolver)
    if anidada is not None:
        return anidada
    for _origen, destino in resultante.path_mappings:
        if isinstance(destino, str) and destino.strip():
            problema = lydarr_data_within(destino, resolver=resolver)
            if problema is not None:
                return _motivo(destino, problema)
    return None


def own_folders_text_problem(changes: Mapping[str, Any]) -> str | None:
    resultante = _resultante(changes)
    if resultante is None:
        return None
    from app.services.rutas import case_twin_problem

    rechazo = _carpetas_problem(resultante, resolver=False)
    return case_twin_problem(_raices_del_cambio(resultante)) or (
        rechazo[1] if rechazo else None
    )


def own_folders_resolved_problem(changes: Mapping[str, Any]) -> str | None:
    resultante = _resultante(changes)
    if resultante is None:
        return None
    rechazo = _carpetas_problem(resultante, resolver=True)
    return None if rechazo is None else rechazo[1]


async def save_recycle_enabled(session: Any, enabled: bool) -> AppSettings:
    fila = await session.scalar(select(Setting).where(Setting.key == "recycle_enabled"))
    if fila is None:
        session.add(Setting(key="recycle_enabled", value=bool(enabled)))
    else:
        fila.value = bool(enabled)
    await session.flush()
    return await load_app_settings(session)


async def save_app_settings(
    session: Any, changes: Mapping[str, Any], *, check_own_folders: bool = True
) -> AppSettings:
    unknown = set(changes) - _FIELD_NAMES
    if unknown:
        raise ValueError(f"Unknown settings: {sorted(unknown)}")
    del_archivo = sorted(HOST_FIELDS & set(changes))
    if del_archivo:
        raise ValueError(
            f"{', '.join(del_archivo)} {('is' if len(del_archivo) == 1 else 'are')} stored in config.xml: change it in Settings › General, or with PUT /api/v1/config/host."
        )
    for key, value in changes.items():
        rejected = setting_problem(key, value)
        if rejected is not None:
            raise ValueError(rejected)
    from app.services.credenciales import guard_on_save

    prestada = guard_on_save(changes, get_app_settings())
    if prestada is not None:
        raise ValueError(prestada)
    if _LRCLIB_FIELDS & set(changes):
        _, problema = lrclib_servers_after(changes)
        if problema is not None:
            raise ValueError(problema)
    if _PAGE_FIELDS & set(changes):
        resultante = replace(
            get_app_settings(),
            **{
                key: _coerce(_normalize(key, changes[key]), getattr(_DEFAULTS, key))
                for key in _PAGE_FIELDS & set(changes)
            },
        )
        for campo, etiqueta in (
            ("page_size_default", "Rows per page"),
            ("artists_page_size", "Artists per page"),
        ):
            if getattr(resultante, campo) > resultante.page_size_max:
                raise ValueError(
                    f"{etiqueta} is {getattr(resultante, campo)}, over the maximum rows per page ({resultante.page_size_max}). Raise the maximum first, or pick a smaller number."
                )
    if check_own_folders:
        problema = await asyncio.to_thread(
            own_folders_problem,
            {key: _normalize(key, value) for key, value in changes.items()},
        )
        if problema is not None:
            raise ValueError(problema)
    changes = {key: _normalize(key, value) for key, value in changes.items()}
    _remember_secrets(changes)
    existing = {row.key: row for row in await session.scalars(select(Setting))}
    for key, value in changes.items():
        try:
            coerced = _coerce(value, getattr(_DEFAULTS, key))
        except ValueError as error:
            raise ValueError(f"{key} {error}") from error
        row = existing.get(key)
        if row is None:
            session.add(Setting(key=key, value=coerced))
        else:
            row.value = coerced
    await session.flush()
    guardados = await load_app_settings(session)
    if "audio_extensions" in changes:
        from app.services.mensajes import clear_message

        await clear_message(session, MESSAGE_AUDIO_EXTENSIONS_FELL_BACK)
        await clear_message(session, MESSAGE_AUDIO_EXTENSIONS_IGNORED)
    if _LRCLIB_FIELDS & set(changes) and (not lrclib_fell_back_on_load()):
        from app.services.mensajes import clear_message

        await clear_message(session, MESSAGE_LRCLIB_FELL_BACK)
    if _OWN_FOLDER_FIELDS & set(changes):
        from app.services.lidarr_config import refresh_own_folder_overlap

        try:
            async with session.begin_nested():
                await refresh_own_folder_overlap(session)
        except Exception:
            from app.core.registro import get_logger

            get_logger("Settings").exception(
                "The own folder overlap check failed after saving; the settings were saved"
            )
    return guardados


def parse_setting(name: str, raw: Any) -> tuple[Any, str | None]:
    normal = _normalize(name, raw)
    rechazo = _rejected(name, normal)
    if rechazo is not None:
        return (None, rechazo)
    try:
        return (_coerce(normal, getattr(_DEFAULTS, name)), None)
    except (TypeError, ValueError) as error:
        return (None, f"{raw!r} is not a valid value ({error})")


async def seed_from_environment(session: Any) -> list[str]:
    existing = {row.key for row in await session.scalars(select(Setting))}
    seeded: list[str] = []
    copia = (os.environ.get("LRCLIB_BASE_URL") or "").strip().rstrip("/")
    if (
        copia
        and (not is_official_lrclib(copia))
        and (not {"lrclib_base_url", "lrclib_mirrors"} & existing)
        and (not os.environ.get("LRCLIB_MIRRORS"))
        and (_url_problem("lrclib_base_url", copia) is None)
        and (_rejected("lrclib_mirrors", [copia]) is None)
    ):
        session.add(Setting(key="lrclib_mirrors", value=[copia]))
        seeded.append("lrclib_mirrors")
        existing |= {"lrclib_base_url", "lrclib_mirrors"}
    for name in sorted(_FIELD_NAMES - _DEL_CONTENEDOR - HOST_FIELDS):
        if name in existing:
            continue
        raw = os.environ.get(name.upper())
        if raw is None or raw == "":
            continue
        value, rejected = parse_setting(name, raw)
        if rejected is not None:
            from app.core.registro import get_logger

            get_logger("Settings").warning(
                "Ignoring %s from the environment: %s", name.upper(), rejected
            )
            continue
        _remember_secrets({name: value})
        session.add(Setting(key=name, value=value))
        seeded.append(name)
    if seeded:
        await session.flush()
        await load_app_settings(session)
    return seeded


_EXTENSIONES_NOMBRADAS = 5
_LARGO_DE_EXTENSION = 10


def _sin_demuxer(value: Any) -> list[str]:
    from app.services.audio import DEMUXER_DE

    if not isinstance(value, (list, tuple)):
        return []
    return [str(ext) for ext in value if ext not in DEMUXER_DE]


def audio_extensions_problem(value: Any) -> str | None:
    from app.services.audio import DEMUXER_DE

    fuera = _sin_demuxer(value)
    if not fuera:
        return None
    nombradas = ", ".join(
        (e[:_LARGO_DE_EXTENSION] for e in fuera[:_EXTENSIONES_NOMBRADAS])
    )
    return f"Lydarr cannot read {nombradas}. Allowed: {', '.join(sorted(DEMUXER_DE))}."


_EXTENSIONES_AVISADAS: set[str] = set()


def _build(stored: Mapping[str, Any]) -> AppSettings:
    host = _HOST
    if host is not None:
        stored = {k: v for k, v in stored.items() if k not in HOST_FIELDS}
    changes: dict[str, Any] = {}
    caidos: list[str] = []
    for key, value in stored.items():
        try:
            changes[key] = _coerce(_normalize(key, value), getattr(_DEFAULTS, key))
            if key in _URLS and _url_problem(key, changes[key]):
                raise ValueError(key)
            rango = _RANGES.get(key)
            if rango is not None and (not rango[0] <= changes[key] <= rango[1]):
                raise ValueError(key)
            if key == "recycle_folder_name" and folder_name_problem(changes[key]):
                raise ValueError(key)
            if key == "url_base" and url_base_problem(changes[key]):
                raise ValueError(key)
            if key == "hygiene_kept_names" and kept_names_problem(changes[key]):
                raise ValueError(key)
        except (ValueError, TypeError):
            changes.pop(key, None)
            from app.core.registro import get_logger

            get_logger("Settings").error(
                "Setting %r holds %s, which cannot be used. Falling back to the default; fix it in Settings to make this stop.",
                key,
                "an address that is not valid" if key in _URLS else repr(value),
            )
            caidos.append(key)
    global _FALLBACK_AUDIO_EXTENSIONS, _IGNORED_AUDIO_EXTENSIONS
    _FALLBACK_AUDIO_EXTENSIONS = ()
    _IGNORED_AUDIO_EXTENSIONS = ()
    if "audio_extensions" in changes:
        fuera = _sin_demuxer(changes["audio_extensions"])
        if fuera:
            quedan = tuple((e for e in changes["audio_extensions"] if e not in fuera))
            changes["audio_extensions"] = quedan or _DEFAULTS.audio_extensions
            if quedan:
                _IGNORED_AUDIO_EXTENSIONS = tuple(fuera)
            else:
                _FALLBACK_AUDIO_EXTENSIONS = tuple(fuera)
            nuevas = sorted(set(fuera) - _EXTENSIONES_AVISADAS)
            if nuevas:
                _EXTENSIONES_AVISADAS.update(nuevas)
                from app.core.registro import get_logger

                get_logger("Settings").warning(
                    "Audio extensions has %s, which Lydarr cannot read; ignoring it. Remove it in Settings > Library.",
                    ", ".join(
                        (
                            e[:_LARGO_DE_EXTENSION]
                            for e in nuevas[:_EXTENSIONES_NOMBRADAS]
                        )
                    ),
                )
    global _FALLBACK_LRCLIB
    _FALLBACK_LRCLIB = ()
    oficial = changes.get("lrclib_base_url", _DEFAULTS.lrclib_base_url)
    if not is_official_lrclib(oficial):
        changes.pop("lrclib_base_url", None)
        _FALLBACK_LRCLIB += ("lrclib_base_url",)
        oficial = _DEFAULTS.lrclib_base_url
    if lrclib_servers_problem(changes.get("lrclib_mirrors", ()), oficial) is not None:
        changes.pop("lrclib_mirrors", None)
        _FALLBACK_LRCLIB += ("lrclib_mirrors",)
    if _FALLBACK_LRCLIB:
        from app.core.registro import get_logger

        get_logger("Settings").error(
            "The LRCLIB server list could not be used as saved (%s). Asking https://lrclib.net meanwhile; fix it in Settings, Matching.",
            ", ".join(_FALLBACK_LRCLIB),
        )
    apagadas = changes.get("disabled_tasks")
    if apagadas:
        from app.core.planificador import internal_task_names

        internas = internal_task_names()
        if internas & {str(item) for item in apagadas}:
            changes["disabled_tasks"] = tuple(
                (nombre for nombre in apagadas if str(nombre) not in internas)
            )
    from app.core.planificador import internal_schedule_keys

    for clave in internal_schedule_keys() & set(changes):
        del changes[clave]
    peligrosos = sorted(set(caidos) & _ACCESS_SETTINGS)
    global _FALLBACK_WIDENED_ACCESS
    _FALLBACK_WIDENED_ACCESS = tuple(peligrosos)
    if peligrosos:
        from app.core.registro import get_logger

        get_logger("Settings").error(
            "These settings govern who can get in and could not be read, so Lydarr is running with the permissive default: %s. Fix them in Settings, General, Security.",
            ", ".join(peligrosos),
        )
    from app.core.config import get_settings

    contenedor = get_settings()
    for key in _DEL_CONTENEDOR:
        changes[key] = getattr(contenedor, key)
    if host is not None:
        changes.update(host.values)
        if host.closed:
            changes["auth_method"] = "always"
    return replace(_DEFAULTS, **changes)


LOG_TOTAL_MAX_BYTES = 5 * 1024 * 1024 * 1024
RETRY_BACKOFF_CEILING_S = 60.0
LRCLIB_PAUSE_CEILING_S = 24 * 3600.0
MESSAGE_ACCESS_FELL_BACK = "access_settings_fell_back"
_ACCESS_SETTINGS = frozenset({"local_networks", "trusted_hosts", "auth_method"})
_FALLBACK_WIDENED_ACCESS: tuple[str, ...] = ()
MESSAGE_LRCLIB_FELL_BACK = "lrclib_servers_fell_back"
MESSAGE_AUDIO_EXTENSIONS_FELL_BACK = "audio_extensions_fell_back"
MESSAGE_AUDIO_EXTENSIONS_IGNORED = "audio_extensions_ignored"
_FALLBACK_AUDIO_EXTENSIONS: tuple[str, ...] = ()


def audio_extensions_fell_back_on_load() -> tuple[str, ...]:
    return _FALLBACK_AUDIO_EXTENSIONS


def audio_extensions_notice(fuera: tuple[str, ...]) -> dict[str, list[str]]:
    return {
        "ignored": [
            "".join((c for c in e if unicodedata.category(c) not in ("Cc", "Cf")))[
                :_LARGO_DE_EXTENSION
            ]
            for e in fuera[:_EXTENSIONES_NOMBRADAS]
        ]
    }


_IGNORED_AUDIO_EXTENSIONS: tuple[str, ...] = ()


def audio_extensions_ignored_on_load() -> tuple[str, ...]:
    return _IGNORED_AUDIO_EXTENSIONS


_FALLBACK_LRCLIB: tuple[str, ...] = ()


def lrclib_fell_back_on_load() -> tuple[str, ...]:
    return _FALLBACK_LRCLIB


_SEED_WIDENED_ACCESS: set[str] = set()


def note_widened_access_seed(field_name: str) -> None:
    _SEED_WIDENED_ACCESS.add(field_name)


def factory_value(name: str) -> Any:
    return getattr(_DEFAULTS, name)


def widened_access_on_load() -> tuple[str, ...]:
    return tuple(sorted({*_FALLBACK_WIDENED_ACCESS, *_SEED_WIDENED_ACCESS}))


_VERDADERO = frozenset({"1", "true", "yes", "on", "y", "t", "enabled", "enable"})
_FALSO = frozenset({"0", "false", "no", "off", "n", "f", "disabled", "disable"})


def _coerce(value: Any, default: Any) -> Any:
    if value is None:
        raise ValueError("cannot be empty")
    if isinstance(default, tuple):
        if isinstance(value, str):
            parts = [part.strip() for part in value.split(",")]
            elementos: tuple[Any, ...] = tuple((part for part in parts if part))
        elif isinstance(value, list | tuple):
            elementos = tuple(value)
        else:
            raise ValueError("must be a list")
        if default and all((isinstance(x, int) for x in default)):
            return tuple((_coerce(elemento, 0) for elemento in elementos))
        return elementos
    if isinstance(default, bool):
        if isinstance(value, str):
            texto = value.strip().lower()
            if texto in _VERDADERO:
                return True
            if texto in _FALSO:
                return False
            raise ValueError(
                "must be true or false. Recognised: "
                + ", ".join(sorted(_VERDADERO | _FALSO))
            )
        if not isinstance(value, bool | int):
            raise ValueError("must be true or false")
        return bool(value)
    if isinstance(default, int) and (not isinstance(default, bool)):
        if isinstance(value, bool) or not isinstance(value, int | float | str):
            raise ValueError("must be a whole number")
        try:
            entero = int(value)
        except (TypeError, ValueError, OverflowError) as error:
            raise ValueError("must be a whole number") from error
        if isinstance(value, float) and (not float(value).is_integer()):
            raise ValueError("must be a whole number")
        return entero
    if isinstance(default, float):
        if isinstance(value, bool) or not isinstance(value, int | float | str):
            raise ValueError("must be a number")
        try:
            numero = float(value)
        except (TypeError, ValueError) as error:
            raise ValueError("must be a number") from error
        if numero != numero or numero in (float("inf"), float("-inf")):
            raise ValueError("must be a real number")
        return numero
    if not isinstance(default, str):
        return value
    return str(value)


def load_app_settings_sync() -> AppSettings:
    global _cache
    from app.core.config import get_settings

    try:
        uri = f"file:{get_settings().database_path}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            rows = connection.execute("SELECT key, value FROM settings").fetchall()
    except sqlite3.Error:
        _cache = _build({})
        return _cache
    stored: dict[str, Any] = {}
    for key, value in rows:
        if key not in _FIELD_NAMES:
            continue
        try:
            stored[key] = json.loads(value)
        except (TypeError, json.JSONDecodeError):
            stored[key] = value
    _cache = _build(stored)
    return _cache


_HOST: Any = None


def host_config_path() -> Path:
    from app.core.config import get_settings
    from app.core.config_xml import FILE_NAME

    return get_settings().config_dir / FILE_NAME


def load_host_config() -> Any:
    global _HOST
    from app.core.config_xml import read_config_xml

    _HOST = read_config_xml(host_config_path())
    return _HOST


def host_config() -> Any:
    return _HOST


def ensure_host_config() -> bool:
    from app.core.config_xml import NEW_INSTALL_HOSTS, write_config_xml
    from app.core.registro import get_logger

    path = host_config_path()
    if presencia.presence(path) is not presencia.Presence.ABSENT:
        return False
    log = get_logger("Settings")
    valores: dict[str, Any] = {
        campo: getattr(_DEFAULTS, campo) for campo in HOST_FIELDS
    }
    valores["trusted_hosts"] = NEW_INSTALL_HOSTS
    for campo in sorted(HOST_FIELDS):
        crudo = os.environ.get(campo.upper())
        if not crudo:
            continue
        valor, problema = parse_setting(campo, crudo)
        if problema is not None:
            log.warning("Ignoring %s from the environment: %s", campo.upper(), problema)
            if campo in {"local_networks", "auth_method"}:
                _SEED_WIDENED_ACCESS.add(campo)
            continue
        valores[campo] = valor
    if not valores["api_key"]:
        from app.api.deps import new_secret

        valores["api_key"] = new_secret("api_key")
    _remember_secrets(valores)
    write_config_xml(path, valores)
    log.info("Created %s", path)
    return True


async def save_host_settings(changes: Mapping[str, Any]) -> AppSettings:
    global _cache, _HOST
    from app.core.config_xml import (
        ConfigXmlError,
        HostConfig,
        read_config_xml,
        write_config_xml,
    )

    ajenos = sorted(set(changes) - HOST_FIELDS)
    if ajenos:
        raise ValueError(f"Not part of config.xml: {ajenos}")
    for key, value in changes.items():
        problema = setting_problem(key, value)
        if problema is not None:
            raise ValueError(problema)
    normales: dict[str, Any] = {}
    for key, value in changes.items():
        try:
            normales[key] = _coerce(_normalize(key, value), getattr(_DEFAULTS, key))
        except ValueError as error:
            raise ValueError(f"{key} {error}") from error
    _remember_secrets(normales)
    path = host_config_path()
    try:
        await asyncio.to_thread(write_config_xml, path, normales)
    except ConfigXmlError as error:
        raise ValueError(str(error)) from error
    releido = await asyncio.to_thread(read_config_xml, path)
    anteriores = _HOST.values if _HOST is not None else {}
    _HOST = HostConfig(
        values={**anteriores, **normales},
        problems=releido.problems if releido is not None else (),
        problem_by_setting=releido.problem_by_setting if releido is not None else {},
        closed=releido.closed if releido is not None else False,
    )
    vigentes = {**normales}
    if _HOST.closed:
        vigentes["auth_method"] = "always"
    _cache = replace(get_app_settings(), **vigentes)
    return _cache


_SEPARADORES_VIEJOS = re.compile("[,;\\s]+")
_ESQUEMA = re.compile("^[A-Za-z][A-Za-z0-9+.-]*://")


def clean_stored_hosts(value: Any) -> tuple[list[str], list[str]]:
    if isinstance(value, str):
        partes = _SEPARADORES_VIEJOS.split(value)
    elif isinstance(value, list | tuple):
        partes = [
            trozo for item in value for trozo in _SEPARADORES_VIEJOS.split(str(item))
        ]
    else:
        return ([], [str(value)])
    validos: list[str] = []
    quitados: list[str] = []
    for parte in partes:
        original = parte.strip()
        if not original:
            continue
        sin_esquema = _ESQUEMA.sub("", original)
        host = sin_esquema.split("/", 1)[0] if sin_esquema != original else original
        try:
            ipaddress.ip_address(host.strip("[]"))
        except ValueError:
            if host.startswith("[") and "]:" in host:
                host = host[: host.index("]") + 1]
            elif host.count(":") == 1:
                host = host.split(":", 1)[0]
        if host and _host_problem(host) is None:
            if host not in validos:
                validos.append(host)
        else:
            quitados.append(original)
    return (validos, quitados)
