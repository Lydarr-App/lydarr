from __future__ import annotations
import glob
import os
from pathlib import Path
from app.core.config import get_settings
from app.core.registro import get_logger
from app.services import presencia
from app.services.rutas import PathValidationError, validate_within_root

log = get_logger("Artwork")


def cache_dir() -> Path:
    return get_settings().mediacover_dir


def _within_cache(relative: str) -> Path:
    if relative.startswith(("/", "\\")) or Path(relative).is_absolute():
        log.error("Image path rejected, it is absolute: %r", relative)
        raise PathValidationError("The image path must be relative")
    root = cache_dir()
    return validate_within_root(root / relative, root=root)


def cache_path(path: str, last_write: str | None) -> Path:
    version = "".join((c for c in last_write or "" if c.isalnum()))[:32] or "0"
    target = Path(path)
    name = f"{target.stem}-{version}{target.suffix}"
    return _within_cache(str(target.parent / name))


def exists(target: Path) -> bool:
    return presencia.presence(target) is presencia.Presence.FILE


def read(target: Path) -> bytes | None:
    try:
        return target.read_bytes()
    except OSError:
        return None


def read_any_version(path: str) -> bytes | None:
    target = Path(path)
    try:
        folder = _within_cache(str(target.parent))
    except PathValidationError:
        return None
    try:
        pattern = f"{glob.escape(target.stem)}-*{glob.escape(target.suffix)}"
        matches = sorted(folder.glob(pattern))
    except OSError:
        return None
    return read(matches[-1]) if matches else None


def store(target: Path, content: bytes) -> None:
    try:
        validate_within_root(target, root=cache_dir())
    except PathValidationError:
        log.error("Refused to cache outside the artwork folder: %s", target)
        return
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f".{target.name}.part")
        temporary.write_bytes(content)
        os.replace(temporary, target)
    except OSError as error:
        log.warning("Could not cache %s: %s", target.name, error)
        return
    stem = glob.escape(target.name.rsplit("-", 1)[0])
    for old in target.parent.glob(f"{stem}-*{glob.escape(target.suffix)}"):
        if old != target:
            old.unlink(missing_ok=True)


__all__ = ["cache_dir", "cache_path", "exists", "read", "read_any_version", "store"]
