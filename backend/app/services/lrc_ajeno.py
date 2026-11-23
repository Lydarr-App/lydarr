from __future__ import annotations
from pathlib import Path
from app.db.base import SQLITE_MAX_INT
from app.db.enums import LyricsSource, LyricsStatus
from app.services.lrc import (
    ISSUE_DENSITY,
    ISSUE_EXCEEDS_DURATION,
    LYDARR_MARK,
    OBSERVATIONS,
    LrcDocument,
    content_fingerprint,
    is_filler_lyric,
    is_instrumental_lrc,
    is_plain_file,
    parse_lyric_file,
    readable_lrc,
    strip_lrc_header,
    unix_newlines,
    validate_lrc,
)
from app.services.otra_version import ends_early, runs_past
from app.services.rutas import PathValidationError, validate_within_root

_LRCLIB_ID_DIGITOS = len(str(SQLITE_MAX_INT))


def read_foreign(target: Path):
    if readable_lrc(target) is None:
        return None
    try:
        target = validate_within_root(target)
    except PathValidationError:
        return None
    try:
        crudo = target.read_bytes()
    except OSError:
        return None
    try:
        texto = crudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = crudo.decode("latin-1")
    document = parse_lyric_file(target, texto)
    if not document.lines:
        return None
    raw = crudo.decode("utf-8", errors="replace").replace("\r\n", "\n")
    raw = raw.replace("\r", "\n")
    cuerpo = raw if is_plain_file(target) else strip_lrc_header(raw)
    return (content_fingerprint(raw), cuerpo, document, texto)


def imported_lyric(
    document: LrcDocument, body: str
) -> tuple[LyricsStatus, str | None, str | None]:
    if is_instrumental_lrc(document):
        return (LyricsStatus.INSTRUMENTAL, None, None)
    if is_filler_lyric(body):
        return (LyricsStatus.POSSIBLE_INSTRUMENTAL, None, None)
    if document.is_synced:
        return (LyricsStatus.SYNCED, body, None)
    return (LyricsStatus.PLAIN, None, plain_body(body))


def plain_body(body: str) -> str:
    return unix_newlines(body).strip()


def not_for_this_audio(
    document: LrcDocument,
    duration_s: float | None,
    title: str | None,
    artist: str | None,
) -> list[str]:
    veredicto = validate_lrc(
        document, duration_s=duration_s, title=title, artist=artist
    )
    if veredicto.valid and (
        not {ISSUE_DENSITY, ISSUE_EXCEEDS_DURATION} & set(veredicto.issues)
    ):
        return []
    return list(veredicto.issues)


ISSUE_INCOMPLETE_SIGNATURE = "incomplete_signature"
ISSUE_ENDS_EARLY = "ends_early"
TIMING_ONLY = frozenset({ISSUE_EXCEEDS_DURATION, ISSUE_ENDS_EARLY}) | OBSERVATIONS


def signature_problem(
    document: LrcDocument,
    duration_s: float | None,
    title: str | None,
    artist: str | None,
) -> str | None:
    etiquetas = document.tags
    falta = (
        artist
        and (not etiquetas.get("ar"))
        or (title and (not etiquetas.get("ti")))
        or (duration_s and duration_s > 0 and (not etiquetas.get("length")))
    )
    return ISSUE_INCOMPLETE_SIGNATURE if falta else None


def doubts_about_yours(
    document: LrcDocument,
    duration_s: float | None,
    title: str | None,
    artist: str | None,
    *,
    duration_suspect: bool = False,
) -> list[str]:
    motivos = not_for_this_audio(document, duration_s, title, artist)
    if not duration_suspect:
        ultima = document.last_sung_s
        if ISSUE_EXCEEDS_DURATION not in motivos and runs_past(ultima, duration_s):
            motivos.append(ISSUE_EXCEEDS_DURATION)
        if ends_early(ultima, duration_s):
            motivos.append(ISSUE_ENDS_EARLY)
    firma = signature_problem(document, duration_s, title, artist)
    return [*motivos, firma] if firma else motivos


def only_timing(motivos: list[str]) -> bool:
    return set(motivos) <= TIMING_ONLY


def origin_of(document: LrcDocument) -> tuple[LyricsSource, int | None]:
    tool = (document.tags.get("re") or "").strip().lower()
    if tool != LYDARR_MARK.lower():
        return (LyricsSource.MANUAL_EXTERNAL, None)
    if (document.tags.get("by") or "").strip().lower() == LYDARR_MARK.lower():
        return (LyricsSource.MANUAL, None)
    crudo = (document.tags.get("lrclib") or "").strip()
    if (
        crudo.isascii()
        and crudo.isdigit()
        and (len(crudo) <= _LRCLIB_ID_DIGITOS)
        and (0 < int(crudo) <= SQLITE_MAX_INT)
    ):
        return (LyricsSource.LRCLIB, int(crudo))
    return (LyricsSource.IMPORT, None)
