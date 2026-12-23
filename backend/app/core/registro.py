from __future__ import annotations
import logging
import logging.handlers
import re
import sys
from collections import deque
from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from app.core.config import get_settings
from app.core.settings_store import SENSITIVE_KEYS, get_app_settings
from app.services import presencia

TRACE = 5
_LEVEL_NAMES: dict[int, str] = {
    TRACE: "Trace",
    logging.DEBUG: "Debug",
    logging.INFO: "Info",
    logging.WARNING: "Warn",
    logging.ERROR: "Error",
    logging.CRITICAL: "Fatal",
}
LEVELS: dict[str, int] = {
    "trace": TRACE,
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warn": logging.WARNING,
    "warning": logging.WARNING,
    "error": logging.ERROR,
    "fatal": logging.CRITICAL,
    "critical": logging.CRITICAL,
}
SELECTABLE_LEVELS: tuple[str, ...] = ("trace", "debug", "info", "warn", "error")
LEVEL_GUIDE: dict[str, dict[str, str]] = {
    "error": {
        "short": "failed, not done",
        "full": "Something failed and was not done.",
    },
    "warn": {
        "short": "went wrong, worked around",
        "full": "Something did not go as expected, and Lydarr worked around it.",
    },
    "info": {
        "short": "what ran and how it ended",
        "full": "What ran and how it ended: one line per task, every change of state and every action on your library. Tasks that run every few minutes only write when something changes or fails. Enough to know whether everything worked.",
    },
    "debug": {
        "short": "+ what each task did inside",
        "full": "Also what each task did inside, file by file and query by query.",
    },
    "trace": {
        "short": "+ every request",
        "full": "Also every request and what the libraries say. For debugging Lydarr itself.",
    },
}
ELEVATED_LEVELS: tuple[str, ...] = ("debug", "trace")


def _install_trace_level() -> None:
    for level, name in _LEVEL_NAMES.items():
        logging.addLevelName(level, name)

    def trace(self: logging.Logger, message: str, *args: Any, **kwargs: Any) -> None:
        if self.isEnabledFor(TRACE):
            self._log(TRACE, message, args, **kwargs)

    logging.Logger.trace = trace


_install_trace_level()
_MIN_SECRET_LENGTH = 8
_SECRET_PATTERN = re.compile(
    "(?i)\\b(apikey|api_key|x-api-key|webhook_token|token|password|secret)(\\s*[=:]\\s*)([^\\s&\\\"',;|]{6,})"
)
_URL_CREDENTIALS = re.compile("(://[^/\\s@:]*:)([^/\\s]+)(@)")
_LEASE_IN_PATH = re.compile("(/playback/leases/)([^/\\s?#\\\"']+)")
_MASK = "•" * 12
_REMEMBERED_LIMIT = 8
_remembered_secrets: deque[str] = deque(maxlen=_REMEMBERED_LIMIT)


def remember_secret(value: str) -> None:
    if not value or len(value) < _MIN_SECRET_LENGTH:
        return
    if value in _remembered_secrets:
        return
    _remembered_secrets.append(value)


def mask_value(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 4:
        return _MASK
    return f"{_MASK}{value[-4:]}"


UPDATE_SERVICE_MASK = "[update service]"


def _hide_update_service(text: str, url: str) -> str:
    url = url.strip()
    if not url:
        return text
    if url in text:
        text = text.replace(url, UPDATE_SERVICE_MASK)
    try:
        host = urlsplit(url).hostname
    except ValueError:
        return text
    if not host or host.lower() not in text.lower():
        return text
    nombre = re.escape(host)
    if "." in host or ":" in host:
        patron = f"(?<![A-Za-z0-9.-]){nombre}(?![A-Za-z0-9-]|\\.[A-Za-z0-9])"
    else:
        patron = f"""(?:(?<=://)|(?<=@)){nombre}(?![A-Za-z0-9.-])|(?<=')(?:{nombre})(?=')|(?<=\\")(?:{nombre})(?=\\")|(?<![A-Za-z0-9.-]){nombre}(?=:\\d)"""
    return re.sub(patron, UPDATE_SERVICE_MASK, text, flags=re.IGNORECASE)


def mask_secrets(text: str) -> str:
    if not text:
        return text
    settings = get_app_settings()
    text = _hide_update_service(text, str(settings.update_check_url or ""))
    conocidos = [str(getattr(settings, key, "") or "") for key in SENSITIVE_KEYS]
    conocidos.extend(_remembered_secrets)
    for secret in sorted(set(conocidos), key=len, reverse=True):
        if len(secret) >= _MIN_SECRET_LENGTH and secret in text:
            text = text.replace(secret, mask_value(secret))
    text = _URL_CREDENTIALS.sub(
        lambda match: f"{match.group(1)}{mask_value(match.group(2))}{match.group(3)}",
        text,
    )
    text = _LEASE_IN_PATH.sub(lambda match: f"{match.group(1)}{_MASK}", text)
    return _SECRET_PATTERN.sub(
        lambda match: f"{match.group(1)}{match.group(2)}{mask_value(match.group(3))}",
        text,
    )


def mask_detail(detail: Any) -> Any:
    if isinstance(detail, str):
        return mask_secrets(detail)
    if isinstance(detail, dict):
        return {key: mask_detail(value) for key, value in detail.items()}
    if isinstance(detail, list | tuple | set):
        return [mask_detail(value) for value in detail]
    return detail


FIELD_SEPARATOR = "|"
_LINE_PATTERN = re.compile(
    "^(?P<ts>\\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2}:\\d{2}\\.\\d{3})\\|(?P<level>[A-Za-z]+)\\|(?P<component>[^|]*)\\|(?P<message>.*)$"
)


def _sangrada(bloque: str) -> str:
    plano = bloque.replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join((f"  {linea}" for linea in plano.split("\n")))


def _una_linea(value: str) -> str:
    return value.replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\r")


class LydarrFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        parts = [
            self.formatTime(record),
            record.levelname,
            _component(record.name),
            _una_linea(record.getMessage()),
        ]
        line = FIELD_SEPARATOR.join(parts)
        if record.exc_info:
            line = f"{line}\n{_sangrada(self.formatException(record.exc_info))}"
        if record.stack_info:
            line = f"{line}\n{_sangrada(self.formatStack(record.stack_info))}"
        return mask_secrets(line)

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
        moment = datetime.fromtimestamp(record.created, tz=local_timezone())
        if datefmt:
            return moment.strftime(datefmt)
        return f"{moment:%Y-%m-%d %H:%M:%S}.{moment.microsecond // 1000:03d}"


def local_now() -> datetime:
    from app.db.base import utcnow

    return (
        utcnow().replace(tzinfo=UTC).astimezone(local_timezone()).replace(tzinfo=None)
    )


def local_day(moment: datetime) -> date:
    return moment.replace(tzinfo=UTC).astimezone(local_timezone()).date()


def local_midnight_utc(day: date) -> datetime:
    inicio = datetime.combine(day, time.min, tzinfo=local_timezone())
    return inicio.astimezone(UTC).replace(tzinfo=None)


def local_timezone() -> ZoneInfo:
    try:
        return ZoneInfo(get_settings().tz)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def _component(logger_name: str) -> str:
    return logger_name.removeprefix(f"{ROOT_LOGGER}.")


ROOT_LOGGER = "lydarr"
LOG_BASENAME = "lydarr"
LOG_SUFFIX = ".txt"
_HANDLER_TAG = "lydarr"
_ADOPTED_LOGGERS = (
    "uvicorn",
    "uvicorn.error",
    "uvicorn.access",
    "httpx",
    "apscheduler",
    "alembic",
)
_NOISY_LOGGERS = (
    "aiosqlite",
    "asyncio",
    "sqlalchemy",
    "httpcore",
    "httpx",
    "multipart",
    "apscheduler",
    "uvicorn.access",
)
_NOISE_FLOOR = logging.WARNING


def get_logger(component: str) -> logging.Logger:
    return logging.getLogger(f"{ROOT_LOGGER}.{component}")


def logs_dir() -> Path:
    directory = get_settings().logs_dir
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def current_log_path() -> Path:
    return logs_dir() / f"{LOG_BASENAME}{LOG_SUFFIX}"


def configure_logging(*, to_console: bool | None = None) -> None:
    settings = get_app_settings()
    level = LEVELS.get(settings.log_level.strip().lower(), logging.INFO)
    console = settings.log_to_console if to_console is None else to_console
    root = logging.getLogger()
    root.setLevel(level)
    logging.getLogger(ROOT_LOGGER).setLevel(level)
    formatter = LydarrFormatter()
    handler = _RotatingLogHandler(
        current_log_path(),
        maxBytes=settings.log_max_bytes,
        backupCount=settings.log_backup_count,
        encoding="utf-8",
    )
    handler.setFormatter(formatter)
    handler.setLevel(level)
    handler.name = _HANDLER_TAG
    _remove_handlers(root)
    root.addHandler(handler)
    if console:
        stream = logging.StreamHandler(sys.stdout)
        stream.setFormatter(formatter)
        stream.setLevel(level)
        stream.name = _HANDLER_TAG
        root.addHandler(stream)
    for name in _ADOPTED_LOGGERS:
        adopted = logging.getLogger(name)
        adopted.handlers.clear()
        adopted.propagate = True
    for name in _NOISY_LOGGERS:
        floor = logging.NOTSET if level <= TRACE else max(level, _NOISE_FLOOR)
        logging.getLogger(name).setLevel(floor)


def _remove_handlers(logger: logging.Logger) -> None:
    for handler in list(logger.handlers):
        if handler.name == _HANDLER_TAG:
            logger.removeHandler(handler)
            handler.close()


class _RotatingLogHandler(logging.handlers.RotatingFileHandler):
    def rotation_filename(self, default_name: str) -> str:
        head, _, index = default_name.rpartition(".")
        if not index.isdigit():
            return default_name
        stem = head.removesuffix(LOG_SUFFIX)
        return f"{stem}.{index}{LOG_SUFFIX}"

    def truncate_now(self) -> None:
        self.acquire()
        try:
            if self.stream is None:
                self.stream = self._open()
            self.stream.flush()
            self.stream.truncate(0)
            self.stream.seek(0)
        finally:
            self.release()


def _active_handler() -> _RotatingLogHandler | None:
    for handler in logging.getLogger().handlers:
        if isinstance(handler, _RotatingLogHandler):
            return handler
    return None


class LogFileError(ValueError):
    pass


_NAME_PATTERN = re.compile(
    f"^{re.escape(LOG_BASENAME)}(\\.\\d{{1,3}})?{re.escape(LOG_SUFFIX)}$"
)


def resolve_log_file(name: str) -> Path:
    if not _NAME_PATTERN.match(name):
        raise LogFileError(f"Invalid log file name: {name}")
    directory = logs_dir().resolve()
    path = (directory / name).resolve()
    if not path.is_relative_to(directory):
        raise LogFileError(f"Invalid log file name: {name}")
    return path


def list_log_files() -> list[dict[str, Any]]:
    directory = logs_dir()
    active = current_log_path()
    entries = []
    for path in directory.iterdir():
        if not _NAME_PATTERN.match(path.name):
            continue
        stat = path.stat()
        entries.append(
            {
                "name": path.name,
                "size": stat.st_size,
                "size_human": human_size(stat.st_size),
                "modified": datetime.fromtimestamp(stat.st_mtime, tz=local_timezone()),
                "current": path == active,
            }
        )
    entries.sort(key=lambda item: _rotation_index(str(item["name"])))
    return entries


def _rotation_index(name: str) -> int:
    middle = name.removeprefix(LOG_BASENAME).removesuffix(LOG_SUFFIX).lstrip(".")
    return int(middle) if middle.isdigit() else 0


MAX_LOGGED_VALUE_CHARS = 200


def acotado(valor: str) -> str:
    if len(valor) <= MAX_LOGGED_VALUE_CHARS:
        return valor
    return (
        valor[:MAX_LOGGED_VALUE_CHARS]
        + f"… (+{len(valor) - MAX_LOGGED_VALUE_CHARS} chars)"
    )


def named(items: Sequence[str], limit: int = 5) -> str:
    if not items:
        return ""
    limpios = [_una_linea(item) for item in items]
    if len(limpios) <= limit:
        return ", ".join(limpios)
    return f"{', '.join(limpios[:limit])} and {len(limpios) - limit} more"


def human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            precision = 0 if unit == "B" else 1
            return f"{value:.{precision}f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def human_duration(seconds: float) -> str:
    total = max(0, round(seconds))
    if total < 60:
        return f"{total} s"
    minutos = round(total / 60)
    if minutos < 60:
        return f"{minutos} min"
    horas, minutos = divmod(minutos, 60)
    if horas < 24:
        return f"{horas} h {minutos} min" if minutos else f"{horas} h"
    dias, horas = divmod(horas, 24)
    return f"{dias} d {horas} h" if horas else f"{dias} d"


def read_log(
    path: Path,
    *,
    min_level: str | None = None,
    grep: str | None = None,
    limit: int = 500,
    offset: int = 0,
) -> dict[str, Any]:
    threshold = LEVELS.get((min_level or "").strip().lower())
    needle = (grep or "").strip().lower()
    total = 0
    matched = 0
    keep: deque[dict[str, Any]] = deque(maxlen=limit + offset)
    for entry in _iter_entries(path):
        total += 1
        if threshold is not None and entry["level_no"] < threshold:
            continue
        if needle and needle not in entry["message"].lower():
            continue
        matched += 1
        keep.append(entry)
    items = list(keep)
    if offset:
        items = items[: max(0, len(items) - offset)]
    return {
        "name": path.name,
        "size": path.stat().st_size
        if presencia.presence(path) is presencia.Presence.FILE
        else 0,
        "lines": total,
        "matched": matched,
        "limit": limit,
        "offset": offset,
        "items": [
            {key: value for key, value in item.items() if key != "level_no"}
            for item in items
        ],
    }


def _iter_entries(path: Path) -> Iterator[dict[str, Any]]:
    if presencia.presence(path) is not presencia.Presence.FILE:
        return
    current: dict[str, Any] | None = None
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for raw in handle:
            line = raw.rstrip("\n")
            match = _LINE_PATTERN.match(line)
            if match is None:
                if current is not None:
                    current["message"] = f"{current['message']}\n{line}"
                continue
            if current is not None:
                yield current
            level = match.group("level")
            current = {
                "timestamp": match.group("ts"),
                "level": level,
                "level_no": LEVELS.get(level.lower(), logging.INFO),
                "component": match.group("component"),
                "message": match.group("message"),
            }
    if current is not None:
        yield current


def clear_log(path: Path) -> None:
    handler = _active_handler()
    if handler is not None and Path(handler.baseFilename) == path:
        handler.truncate_now()
        return
    path.unlink(missing_ok=True)


__all__ = [
    "ELEVATED_LEVELS",
    "MAX_LOGGED_VALUE_CHARS",
    "LEVELS",
    "LEVEL_GUIDE",
    "SELECTABLE_LEVELS",
    "TRACE",
    "LogFileError",
    "acotado",
    "clear_log",
    "configure_logging",
    "current_log_path",
    "get_logger",
    "human_size",
    "list_log_files",
    "logs_dir",
    "mask_secrets",
    "mask_value",
    "read_log",
    "remember_secret",
    "resolve_log_file",
]
