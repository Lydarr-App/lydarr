from __future__ import annotations
import errno
import hashlib
import os
import re
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from app import __version__
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings
from app.services import apertura
from app.services.normalizacion import artist_matches, title_matches
from app.services.rutas import path_key, readable_size

log = get_logger("Lrc")
_TIMESTAMP = re.compile("\\[(\\d{1,3}):(\\d{1,2})(?:[.:](\\d{1,3}))?\\]")
_TAG = re.compile("^\\[([a-zA-Z#][a-zA-Z0-9#_-]*):(.*)\\]$")
_HEADER_KEYS = frozenset(
    {"ar", "al", "ti", "au", "by", "length", "re", "ve", "tool", "#", "lrclib"}
)
LYDARR_MARK = "Lydarr"
ISSUE_EMPTY = "empty"
ISSUE_UNORDERED = "unordered_timestamps"
ISSUE_EXCEEDS_DURATION = "exceeds_duration"
ISSUE_DENSITY = "implausible_density"
ISSUE_TITLE_MISMATCH = "title_mismatch"
ISSUE_ARTIST_MISMATCH = "artist_mismatch"
ISSUE_ENCODING = "encoding"
ISSUE_LINE_ENDINGS = "line_endings"
OBSERVATIONS = frozenset({ISSUE_EXCEEDS_DURATION, ISSUE_LINE_ENDINGS})
ISSUE_UNREADABLE = "unreadable_file"


@dataclass(frozen=True, slots=True)
class LrcLine:
    timestamp_s: float | None
    text: str


@dataclass(frozen=True, slots=True)
class LrcDocument:
    tags: dict[str, str]
    lines: tuple[LrcLine, ...]

    @property
    def is_synced(self) -> bool:
        return any((line.timestamp_s is not None for line in self.lines))

    @property
    def timestamps(self) -> tuple[float, ...]:
        return tuple(
            (line.timestamp_s for line in self.lines if line.timestamp_s is not None)
        )

    @property
    def last_timestamp_s(self) -> float | None:
        stamps = self.timestamps
        return max(stamps) if stamps else None

    @property
    def last_sung_s(self) -> float | None:
        cantadas = [
            line.timestamp_s
            for line in self.lines
            if line.timestamp_s is not None and line.text.strip()
        ]
        return max(cantadas) if cantadas else None

    @property
    def plain_text(self) -> str:
        return "\n".join((line.text for line in self.lines))


@dataclass(frozen=True, slots=True)
class LrcValidation:
    valid: bool
    issues: tuple[str, ...]
    noted: tuple[str, ...] = ()


SYNCED_SUFFIX = ".lrc"
PLAIN_SUFFIX = ".txt"


def lrc_path_for(audio_path: str | os.PathLike[str]) -> Path:
    return Path(audio_path).with_suffix(SYNCED_SUFFIX)


def txt_path_for(audio_path: str | os.PathLike[str]) -> Path:
    return Path(audio_path).with_suffix(PLAIN_SUFFIX)


def lyric_paths_for(audio_path: str | os.PathLike[str]) -> tuple[Path, Path]:
    return (lrc_path_for(audio_path), txt_path_for(audio_path))


def is_plain_file(path: str | os.PathLike[str]) -> bool:
    return Path(path).suffix.lower() == PLAIN_SUFFIX


def lyric_file_for(
    audio_path: str | os.PathLike[str], written: str | os.PathLike[str] | None = None
) -> Path:
    txt = txt_path_for(audio_path)
    if written is not None and path_key(written) == path_key(txt):
        return txt
    return lrc_path_for(audio_path)


def lrc_on_disk(
    audio_path: str | os.PathLike[str], written: str | os.PathLike[str] | None = None
) -> bool | None:
    return lrc_present(lyric_file_for(audio_path, written))


def lyric_destination(
    audio_path: str | os.PathLike[str],
    *,
    has_synced: bool,
    has_plain: bool,
    instrumental: bool = False,
) -> Path | None:
    if instrumental:
        return None
    if has_synced:
        return lrc_path_for(audio_path)
    if has_plain:
        return txt_path_for(audio_path)
    return None


LYRIC_SUFFIXES = frozenset({SYNCED_SUFFIX[1:], PLAIN_SUFFIX[1:]})


def parse_plain(text: str) -> LrcDocument:
    lines = tuple(
        (
            LrcLine(timestamp_s=None, text=stripped)
            for raw in text.splitlines()
            if (stripped := raw.strip())
        )
    )
    return LrcDocument(tags={}, lines=lines)


def parse_lyric_file(path: str | os.PathLike[str], text: str) -> LrcDocument:
    return parse_plain(text) if is_plain_file(path) else parse_lrc(text)


def parse_lrc(text: str) -> LrcDocument:
    tags: dict[str, str] = {}
    lines: list[LrcLine] = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped:
            continue
        tag = _TAG.match(stripped)
        if tag is not None:
            tags[tag.group(1).lower()] = tag.group(2).strip()
            continue
        stamps = list(_TIMESTAMP.finditer(stripped))
        if not stamps:
            lines.append(LrcLine(timestamp_s=None, text=stripped))
            continue
        content = stripped[stamps[-1].end() :].strip()
        for stamp in stamps:
            lines.append(LrcLine(timestamp_s=_to_seconds(stamp), text=content))
    return LrcDocument(tags=tags, lines=tuple(lines))


INSTRUMENTAL_LINE = "[Instrumental]"


def is_instrumental_lrc(document: LrcDocument) -> bool:
    versos = [linea.text for linea in document.lines if linea.text]
    return versos == [INSTRUMENTAL_LINE]


def is_filler_lyric(text: str | None) -> bool:
    if not text or not text.strip():
        return False
    palabras = get_app_settings().lyric_filler_words
    relleno = {_solo_letras(palabra) for palabra in palabras}
    versos = [_solo_letras(linea.text) for linea in parse_lrc(text).lines]
    return all((verso == "" or verso in relleno for verso in versos))


def _solo_letras(texto: str) -> str:
    return "".join((caracter for caracter in texto.casefold() if caracter.isalnum()))


@dataclass(frozen=True, slots=True)
class LrcFile:
    document: LrcDocument
    raw: str
    size_bytes: int
    encoding: str
    line_endings: str

    @property
    def encoding_ok(self) -> bool:
        return self.encoding == "UTF-8"

    @property
    def line_endings_ok(self) -> bool:
        return self.line_endings == "LF"

    @property
    def as_written(self) -> bool:
        return self.encoding_ok and self.line_endings_ok


def read_lrc_bytes(
    path: str | os.PathLike[str], *, within_root: bool = False
) -> bytes | None:
    tope = get_app_settings().lrc_max_size_kb * 1024
    try:
        fd = apertura.open_regular(path, within_root=within_root, max_bytes=tope)
    except apertura.TooLarge as error:
        log.warning(
            "Ignoring %r: %d bytes is over the %d KB limit for a lyric file",
            str(path),
            error.size,
            get_app_settings().lrc_max_size_kb,
        )
        return None
    except apertura.NotOpenable:
        return None
    except OSError as error:
        if error.errno not in (errno.ELOOP, errno.ENOENT, errno.ENOTDIR):
            log.warning("Could not check %s: %s", path, error)
        return None
    try:
        with os.fdopen(fd, "rb") as archivo:
            datos = archivo.read(tope + 1)
    except OSError as error:
        log.warning("Could not read %s: %s", path, error)
        return None
    if len(datos) > tope:
        log.warning("Ignoring %r: it grew past the lyric file limit", str(path))
        return None
    return datos


def lrc_present(path: str | os.PathLike[str]) -> bool | None:
    try:
        Path(path).lstat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError as error:
        log.warning("Could not check %s: %s", path, error)
        return None
    return True


def read_lrc_detail(
    path: str | os.PathLike[str], *, within_root: bool = False
) -> LrcFile | None:
    raw_bytes = read_lrc_bytes(path, within_root=within_root)
    if raw_bytes is None:
        return None
    target = Path(path)
    text: str | None = None
    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        try:
            text = raw_bytes.decode("utf-8-sig")
            encoding = "UTF-8 with BOM"
        except UnicodeDecodeError:
            text = None
    if text is None:
        try:
            text = raw_bytes.decode("utf-8")
            encoding = "UTF-8"
        except UnicodeDecodeError:
            text = raw_bytes.decode("latin-1")
            encoding = "Latin-1"
    if b"\r\n" in raw_bytes:
        endings = "CRLF"
    elif b"\r" in raw_bytes:
        endings = "CR"
    else:
        endings = "LF"
    return LrcFile(
        document=parse_lyric_file(target, text),
        raw=text,
        size_bytes=len(raw_bytes),
        encoding=encoding,
        line_endings=endings,
    )


def read_lrc_file(path: str | os.PathLike[str]) -> LrcDocument | None:
    detalle = read_lrc_detail(path)
    return detalle.document if detalle is not None else None


def validate_lrc(
    document: LrcDocument,
    *,
    duration_s: float | None = None,
    title: str | None = None,
    artist: str | None = None,
    encoding_ok: bool | None = None,
    line_endings_ok: bool | None = None,
    duration_tolerance_s: float | None = None,
    max_lines_per_minute: float | None = None,
) -> LrcValidation:
    settings = get_app_settings()
    tolerance = (
        settings.lrc_duration_tolerance_s
        if duration_tolerance_s is None
        else duration_tolerance_s
    )
    density_limit = (
        settings.lrc_max_lines_per_minute
        if max_lines_per_minute is None
        else max_lines_per_minute
    )
    issues: list[str] = []
    if not document.lines:
        return LrcValidation(valid=False, issues=(ISSUE_EMPTY,))
    sung = [
        line.timestamp_s
        for line in document.lines
        if line.text and line.text.strip() and (line.timestamp_s is not None)
    ]
    if sung and sung != sorted(sung):
        issues.append(ISSUE_UNORDERED)
    if duration_s and duration_s > 0:
        last = document.last_timestamp_s
        if last is not None and last > duration_s + tolerance:
            issues.append(ISSUE_EXCEEDS_DURATION)
        minutes = duration_s / 60
        if minutes > 0 and len(document.lines) / minutes > density_limit:
            issues.append(ISSUE_DENSITY)
    header_title = document.tags.get("ti")
    if title and header_title and (not title_matches(title, header_title)):
        issues.append(ISSUE_TITLE_MISMATCH)
    header_artist = document.tags.get("ar")
    if artist and header_artist and (not artist_matches(artist, header_artist)):
        issues.append(ISSUE_ARTIST_MISMATCH)
    if encoding_ok is False:
        issues.append(ISSUE_ENCODING)
    if line_endings_ok is False:
        issues.append(ISSUE_LINE_ENDINGS)
    observaciones = observations_for(synced=document.is_synced)
    return LrcValidation(
        valid=not set(issues) - observaciones,
        issues=tuple(issues),
        noted=tuple((issue for issue in issues if issue in observaciones)),
    )


def observations_for(*, synced: bool | None) -> frozenset[str]:
    return OBSERVATIONS if synced else OBSERVATIONS | {ISSUE_DENSITY}


def noted_issues(issues: list[str] | None, *, synced: bool | None) -> list[str]:
    observaciones = observations_for(synced=synced)
    return [issue for issue in issues or () if issue in observaciones]


def _to_seconds(match: re.Match[str]) -> float:
    minutes = int(match.group(1))
    seconds = int(match.group(2))
    fraction = match.group(3)
    hundredths = 0.0
    if fraction:
        hundredths = int(fraction) / 10 ** len(fraction)
    return minutes * 60 + seconds + hundredths


def strip_lrc_header(text: str) -> str:
    lines = text.splitlines()
    primera = 0
    for indice, raw in enumerate(lines):
        stripped = raw.strip()
        if not stripped or _is_header(stripped):
            primera = indice + 1
            continue
        break
    return "\n".join(lines[primera:])


def _is_header(linea: str) -> bool:
    etiqueta = _TAG.match(linea)
    return etiqueta is not None and etiqueta.group(1).lower() in _HEADER_KEYS


def without_header(text: str) -> str:
    primera = next((linea.strip() for linea in text.splitlines() if linea.strip()), "")
    return strip_lrc_header(text) if _is_header(primera) else text


def sort_verses(body: str) -> str:
    lines = body.splitlines()
    stamped = [
        (index, line, match)
        for index, line in enumerate(lines)
        if (match := _TIMESTAMP.match(line)) and line[match.end() :].strip()
    ]
    if not stamped:
        return body
    times = [_to_seconds(match) for _, _, match in stamped]
    if times == sorted(times):
        return body
    ordered = [
        stamped[position][1]
        for position in sorted(range(len(stamped)), key=lambda index: times[index])
    ]
    result = list(lines)
    for (index, _, _), line in zip(stamped, ordered, strict=True):
        result[index] = line
    return "\n".join(result)


def build_lrc(
    body: str,
    *,
    artist: str | None = None,
    title: str | None = None,
    album: str | None = None,
    duration_s: float | None = None,
    by: str | None = None,
    original_artist: str | None = None,
    lrclib_id: int | None = None,
) -> str:
    header: list[str] = []
    if artist:
        header.append(f"[ar:{artist}]")
    if title:
        header.append(f"[ti:{title}]")
    if album:
        header.append(f"[al:{album}]")
    if duration_s and duration_s > 0:
        header.append(f"[length:{format_length(duration_s)}]")
    if by:
        header.append(f"[by:{by}]")
    if lrclib_id:
        header.append(f"[lrclib:{lrclib_id}]")
    header.append(f"[re:{LYDARR_MARK}]")
    header.append(f"[ve:{__version__}]")
    if original_artist:
        header.append(f"[#:Lyrics from the original recording by {original_artist}]")
    text = "\n".join(header) + "\n\n" + body.strip("\n")
    return text + "\n"


def format_length(duration_s: float) -> str:
    total = int(round(duration_s))
    return f"{total // 60:02d}:{total % 60:02d}"


def unix_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def write_lrc_atomic(path: str | os.PathLike[str], text: str) -> None:
    text = unix_newlines(text)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        newline="\n",
        dir=target.parent,
        prefix=f".{target.name}.",
        suffix=".tmp",
        delete=False,
    )
    temporary = Path(handle.name)
    try:
        with handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
        _confirm_written(target, len(text.encode("utf-8")))
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def _confirm_written(target: Path, expected: int) -> None:
    quedo = readable_size(target)
    if quedo is None:
        raise OSError(f"wrote {target}, but it cannot be read back")
    if quedo != expected:
        raise OSError(
            f"wrote {target}, but it measures {quedo} bytes instead of {expected}"
        )


def content_fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def lyric_fingerprint(synced: str | None, plain: str | None) -> str:
    return content_fingerprint(synced or plain or "")


def acceptance_fingerprint(raw: str) -> str:
    return content_fingerprint(unix_newlines(raw))


def keep_acceptance_current(row: Any, fingerprint: str | None) -> None:
    if row.lrc_accepted_at is None or fingerprint is None:
        return
    if row.lrc_accepted_fingerprint is None:
        row.lrc_accepted_fingerprint = fingerprint
    elif row.lrc_accepted_fingerprint != fingerprint:
        row.lrc_accepted_at = None
        row.lrc_accepted_fingerprint = None


class LyricTooBig(ValueError):
    pass


def lyric_problem(text: str | None) -> str | None:
    if text is None:
        return None
    tope = get_app_settings().lyric_max_size_kb * 1024
    crudo = text.encode("utf-8", "surrogatepass")
    if len(crudo) > tope:
        return f"is {-(-len(crudo) // 1024)} KB, over the {get_app_settings().lyric_max_size_kb} KB limit for a lyric"
    lineas = text.splitlines()
    if len(lineas) > tope // 8:
        return f"has {len(lineas)} lines, which is not a lyric"
    largo = max((len(linea) for linea in lineas), default=0)
    if largo > tope // 4:
        return f"has a {largo} character line, which is not a lyric"
    for caracter in text:
        if caracter in "\n\r\t":
            continue
        if unicodedata.category(caracter) in ("Cc", "Cs"):
            return f"contains a control character (U+{ord(caracter):04X})"
    return None
