from __future__ import annotations
import asyncio
import json
import math
import os
import re
import stat
import subprocess
import threading
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings
from app.services.letra_incrustada import is_junk, is_lyrics_key, shown_by_players

log = get_logger("Audio")
_TIME_LINE = re.compile("time=(\\d+):(\\d{2}):(\\d{2}(?:\\.\\d+)?)")
_HASH_LINE = re.compile("^MD5=([0-9a-f]{32})$", re.MULTILINE)
DEMUXER_DE: dict[str, tuple[str, ...]] = {
    "mp3": ("mp3",),
    "mp2": ("mp3", "mpegts"),
    "mpga": ("mp3",),
    "flac": ("flac",),
    "m4a": ("mov",),
    "mp4": ("mov",),
    "m4b": ("mov",),
    "m4p": ("mov",),
    "alac": ("mov",),
    "als": ("mov",),
    "ogg": ("ogg",),
    "oga": ("ogg",),
    "opus": ("ogg",),
    "spx": ("ogg",),
    "wav": ("wav", "w64"),
    "wave": ("wav",),
    "wma": ("asf",),
    "aac": ("aac",),
    "aiff": ("aiff",),
    "aif": ("aiff",),
    "aifc": ("aiff",),
    "ape": ("ape",),
    "wv": ("wv",),
    "dsf": ("dsf",),
    "dff": ("iff",),
    "tta": ("tta",),
    "shn": ("shn",),
    "tak": ("tak",),
    "mpc": ("mpc", "mpc8"),
    "mka": ("matroska",),
    "webm": ("matroska",),
    "weba": ("matroska",),
    "ac3": ("ac3", "eac3"),
    "dts": ("dts",),
    "ra": ("rm",),
    "au": ("au",),
    "amr": ("amr", "amrnb", "amrwb"),
    "caf": ("caf",),
}
SOLO_ARCHIVOS_LOCALES: tuple[str, ...] = (
    "-format_whitelist",
    ",".join(sorted({d for demuxers in DEMUXER_DE.values() for d in demuxers})),
    "-protocol_whitelist",
    "file",
)
_TAG_ALIASES: dict[str, tuple[str, ...]] = {
    "title": ("title",),
    "artist": ("artist",),
    "album": ("album",),
    "album_artist": ("album_artist", "albumartist", "album artist", "tpe2"),
    "recording_mbid": ("musicbrainz_trackid", "musicbrainz track id"),
    "track_mbid": ("musicbrainz_releasetrackid", "musicbrainz release track id"),
    "album_mbid": ("musicbrainz_albumid", "musicbrainz album id"),
}


class AudioReadError(Exception):
    pass


class AudioTimeout(AudioReadError):
    pass


@dataclass(frozen=True, slots=True)
class AudioTags:
    title: str | None = None
    artist: str | None = None
    album: str | None = None
    album_artist: str | None = None
    recording_mbid: str | None = None
    track_mbid: str | None = None
    album_mbid: str | None = None
    has_lyrics: bool = False
    has_lyrics_junk: bool = False
    year: int | None = None


@dataclass(frozen=True, slots=True)
class ProbeResult:
    reported_duration_s: float | None
    codec: str | None
    bitrate: int | None
    sample_rate: int | None
    channels: int | None
    bit_depth: int | None
    has_cover: bool
    tags: AudioTags


@dataclass(frozen=True, slots=True)
class HashResult:
    md5: str
    measured_duration_s: float | None


@dataclass(frozen=True, slots=True)
class AudioFile:
    path: str
    size: int
    mtime: float
    extension: str
    audio_hash: str
    duration_s: float | None
    duration_suspect: bool
    reported_duration_s: float | None
    measured_duration_s: float | None
    codec: str | None
    bitrate: int | None
    sample_rate: int | None
    channels: int | None
    bit_depth: int | None
    has_cover: bool
    tags: AudioTags


def probe_audio(path: str | os.PathLike[str]) -> ProbeResult:
    payload = _probe_payload(path)
    stream = _audio_stream(payload)
    container = payload.get("format", {})
    tags = _merged_tags(stream, container)
    return ProbeResult(
        reported_duration_s=_as_float(stream.get("duration"))
        or _as_float(container.get("duration")),
        codec=stream.get("codec_name"),
        bitrate=_as_int(stream.get("bit_rate")) or _as_int(container.get("bit_rate")),
        sample_rate=_as_int(stream.get("sample_rate")),
        channels=_as_int(stream.get("channels")),
        bit_depth=1
        if is_dsd(stream.get("codec_name"))
        else _as_int(stream.get("bits_per_raw_sample"))
        or _as_int(stream.get("bits_per_sample"))
        or None,
        has_cover=any(
            (flujo.get("codec_type") == "video" for flujo in payload.get("streams", []))
        ),
        tags=_extract_tags(tags),
    )


def compute_audio_hash(
    path: str | os.PathLike[str], *, decode: bool = False
) -> HashResult:
    settings = get_app_settings()
    args = [
        settings.ffmpeg_path,
        "-nostdin",
        "-hide_banner",
        *SOLO_ARCHIVOS_LOCALES,
        "-i",
        str(path),
        "-map",
        "0:a:0",
        *(() if decode else ("-c", "copy")),
        "-f",
        "hash",
        "-hash",
        "md5",
        "-",
    ]
    completed = _run_raw(args, timeout=settings.audio_hash_timeout_s, path=path)
    match = _HASH_LINE.search(completed.stdout)
    if match is None:
        raise AudioReadError("ffmpeg returned no hash")
    result = HashResult(
        md5=match.group(1), measured_duration_s=_last_reported_time(completed.stderr)
    )
    log.trace(
        "%s -> %s, measured duration %s s",
        " ".join(args),
        result.md5,
        f"{result.measured_duration_s:.2f}"
        if result.measured_duration_s is not None
        else "unknown",
    )
    return result


def extract_cover(path: str | os.PathLike[str]) -> bytes | None:
    settings = get_app_settings()
    tope = settings.cover_max_size_kb * 1024
    args = [
        settings.ffmpeg_path,
        "-nostdin",
        "-hide_banner",
        "-v",
        "error",
        *SOLO_ARCHIVOS_LOCALES,
        "-i",
        str(path),
        "-map",
        "0:v:0",
        "-c",
        "copy",
        "-f",
        "image2pipe",
        "-",
    ]
    try:
        codigo, datos, pasada = _salida_con_tope(
            args, tope, settings.cover_extract_timeout_s
        )
    except FileNotFoundError:
        log.error("Tool not found: %s. ffmpeg is a required dependency.", args[0])
        return None
    except subprocess.TimeoutExpired:
        log.warning("Gave up extracting the cover of %r", str(path))
        return None
    if pasada:
        log.warning(
            "The embedded cover of %r is larger than the %d KB limit, so Lydarr does not show it; the file is untouched. Raise Largest cover shown in Settings, Library, Scanning if this is normal for your library.",
            str(path),
            settings.cover_max_size_kb,
        )
        return None
    if codigo != 0 or not datos:
        return None
    return datos


def _salida_con_tope(
    args: list[str], tope: int, timeout: float
) -> tuple[int, bytes, bool]:
    proceso = subprocess.Popen(
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    vencido = threading.Event()

    def matar() -> None:
        vencido.set()
        proceso.kill()

    reloj = threading.Timer(timeout, matar)
    reloj.start()
    trozos: list[bytes] = []
    leidos = 0
    pasada = False
    try:
        assert proceso.stdout is not None
        while trozo := proceso.stdout.read(_TROZO):
            leidos += len(trozo)
            if leidos > tope:
                pasada = True
                proceso.kill()
                break
            trozos.append(trozo)
        proceso.wait()
    finally:
        reloj.cancel()
        if proceso.poll() is None:
            proceso.kill()
            proceso.wait()
        if proceso.stdout is not None:
            proceso.stdout.close()
    if vencido.is_set() and proceso.returncode != 0:
        raise subprocess.TimeoutExpired(args, timeout)
    return (proceso.returncode, b"".join(trozos), pasada)


_TROZO = 64 * 1024
DECODED_HASH_CODECS = frozenset({"ape"})


def release_page_cache(path: Path) -> None:
    consejo = getattr(os, "posix_fadvise", None)
    if consejo is None:
        return
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return
        consejo(fd, 0, 0, os.POSIX_FADV_DONTNEED)
    except OSError:
        pass
    finally:
        os.close(fd)


def read_audio(path: str | os.PathLike[str]) -> AudioFile:
    target = Path(path)
    try:
        stats = target.stat()
    except OSError as error:
        motivo = error.strerror or str(error)
        raise AudioReadError(f"Could not open the file: {motivo}") from error
    probe = probe_audio(target)
    try:
        digest = compute_audio_hash(target, decode=probe.codec in DECODED_HASH_CODECS)
    finally:
        release_page_cache(target)
    duration = digest.measured_duration_s or probe.reported_duration_s
    return AudioFile(
        path=str(target),
        size=stats.st_size,
        mtime=stats.st_mtime,
        extension=target.suffix.lstrip(".").lower(),
        audio_hash=digest.md5,
        duration_s=duration,
        duration_suspect=not usable_duration(duration),
        reported_duration_s=probe.reported_duration_s,
        measured_duration_s=digest.measured_duration_s,
        codec=probe.codec,
        bitrate=probe.bitrate,
        sample_rate=probe.sample_rate,
        channels=probe.channels,
        bit_depth=probe.bit_depth,
        has_cover=probe.has_cover,
        tags=probe.tags,
    )


def needs_rehash(
    *,
    current_size: int,
    current_mtime: float,
    stored_size: int | None,
    stored_mtime: float | None,
    mtime_tolerance_s: float | None = None,
) -> bool:
    if stored_size is None or stored_mtime is None:
        return True
    if current_size != stored_size:
        return True
    settings = get_app_settings()
    tolerance = (
        settings.mtime_tolerance_s if mtime_tolerance_s is None else mtime_tolerance_s
    )
    return abs(current_mtime - stored_mtime) > tolerance


_TIMEOUT_RETRIES = 1


def _run_raw(
    args: list[str], *, timeout: int, path: str | os.PathLike[str]
) -> subprocess.CompletedProcess[str]:
    for attempt in range(_TIMEOUT_RETRIES + 1):
        try:
            return _run_once(args, timeout=timeout, path=path)
        except AudioReadError as error:
            if attempt >= _TIMEOUT_RETRIES or not isinstance(error, AudioTimeout):
                raise
            log.debug("Retrying after a timeout: %s", path)
    raise AssertionError("inalcanzable")


def _run_once(
    args: list[str], *, timeout: int, path: str | os.PathLike[str]
) -> subprocess.CompletedProcess[str]:
    try:
        completed = subprocess.run(
            args, capture_output=True, text=True, timeout=timeout, check=False
        )
    except FileNotFoundError as error:
        raise AudioReadError(
            f"Tool not found: {args[0]}. ffmpeg and ffprobe are required dependencies."
        ) from error
    except subprocess.TimeoutExpired as error:
        raise AudioTimeout(
            f"Gave up after {timeout} s waiting for {Path(path).name}. This usually means the drive was busy, not that the file is damaged: try again when the library is idle, or raise the timeout."
        ) from error
    if completed.returncode != 0:
        detail = completed.stderr.strip().splitlines()
        razon = detail[-1].strip() if detail else "no detail"
        prefijo = f"{path}:"
        if razon.startswith(prefijo):
            razon = razon[len(prefijo) :].strip()
        raise AudioReadError(f"{Path(args[0]).name}: {razon}")
    return completed


def _probe_payload(path: str | os.PathLike[str]) -> dict:
    settings = get_app_settings()
    output = _run_raw(
        [
            settings.ffprobe_path,
            "-hide_banner",
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            *SOLO_ARCHIVOS_LOCALES,
            str(path),
        ],
        timeout=settings.ffprobe_timeout_s,
        path=path,
    ).stdout
    try:
        return json.loads(output)
    except json.JSONDecodeError as error:
        raise AudioReadError("ffprobe returned something that is not JSON") from error


def _audio_stream(payload: dict) -> dict:
    stream = _first_audio_stream(payload)
    if stream is None:
        raise AudioReadError("The file has no audio stream")
    return stream


def _first_audio_stream(payload: dict) -> dict | None:
    for stream in payload.get("streams", []):
        if stream.get("codec_type") == "audio":
            return stream
    return None


def _last_reported_time(stderr: str) -> float | None:
    matches = _TIME_LINE.findall(stderr)
    if not matches:
        return None
    hours, minutes, seconds = matches[-1]
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _merged_tags(stream: dict, container: dict) -> dict[str, str]:
    return {**_lower_keys(stream.get("tags")), **_lower_keys(container.get("tags"))}


def read_all_tags(path: str | os.PathLike[str]) -> dict[str, str]:
    payload = _probe_payload(path)
    stream = _audio_stream(payload)
    return _merged_tags(stream, payload.get("format", {}))


def _lower_keys(tags: dict | None) -> dict[str, str]:
    if not tags:
        return {}
    return {str(key).lower(): value for key, value in tags.items()}


def _extract_tags(tags: dict[str, str]) -> AudioTags:
    values = {
        field: _first_present(tags, aliases) for field, aliases in _TAG_ALIASES.items()
    }
    letras = [
        str(value)
        for key, value in tags.items()
        if is_lyrics_key(key) and str(value).strip()
    ]
    has_lyrics = any(
        (
            shown_by_players(key) and str(value).strip() and (not is_junk(str(value)))
            for key, value in tags.items()
        )
    )
    return AudioTags(
        **values,
        has_lyrics=has_lyrics,
        has_lyrics_junk=any((is_junk(texto) for texto in letras)),
        year=_year_of(_first_present(tags, _YEAR_ALIASES)),
    )


_YEAR_ALIASES: tuple[str, ...] = (
    "originaldate",
    "original_date",
    "originalyear",
    "tdor",
    "tory",
    "date",
    "year",
    "tdrc",
    "tyer",
)
_YEAR = re.compile("(?<!\\d)(\\d{4})(?!\\d)")


def _year_of(valor: str | None) -> int | None:
    if not valor:
        return None
    encontrado = _YEAR.search(valor)
    if encontrado is None:
        return None
    anio = int(encontrado.group(1))
    return anio if 1877 <= anio <= 2999 else None


def _first_present(tags: dict[str, str], aliases: tuple[str, ...]) -> str | None:
    for alias in aliases:
        value = tags.get(alias)
        if value is not None and str(value).strip():
            return str(value).strip()
    return None


_LOSSLESS_FALLBACK = frozenset(
    {
        "flac",
        "alac",
        "mp4als",
        "tta",
        "wmalossless",
        "ape",
        "shorten",
        "truehd",
        "mlp",
        "pcm_s16le",
        "pcm_s16be",
        "pcm_s24le",
        "pcm_s24be",
        "pcm_s32le",
        "pcm_s32be",
        "pcm_u8",
        "pcm_s8",
        "pcm_f32le",
        "pcm_f32be",
        "pcm_f64le",
        "pcm_f64be",
    }
)
_LOSSY_FALLBACK = frozenset(
    {
        "mp3",
        "aac",
        "vorbis",
        "opus",
        "wmav1",
        "wmav2",
        "wmapro",
        "ac3",
        "eac3",
        "mp2",
        "amr_nb",
        "amr_wb",
        "pcm_alaw",
        "pcm_mulaw",
        "musepack7",
        "musepack8",
        "atrac3",
        "atrac3p",
        "cook",
        "sipr",
        "qdm2",
        "speex",
    }
)
_AMBIGUOUS_FALLBACK = frozenset({"wavpack", "bonk", "dts", "rka"})
HI_RES_BITS = 24
BITRATE_TIERS: tuple[int, ...] = (320, 192, 0)
STANDARD_SAMPLE_RATES: tuple[int, ...] = (
    8000,
    22050,
    32000,
    44100,
    48000,
    88200,
    96000,
    192000,
)
CD_RATE_HZ = 44100
HI_RES_RATE_HZ = 88200


@dataclass(frozen=True)
class QualityProfile:
    key: str
    label: str
    min_depth: int
    max_depth: int | None
    min_rate: int
    max_rate: int | None


QUALITY_PROFILES: tuple[QualityProfile, ...] = (
    QualityProfile(
        key="hi_res",
        label="Hi-Res",
        min_depth=HI_RES_BITS,
        max_depth=None,
        min_rate=HI_RES_RATE_HZ,
        max_rate=None,
    ),
    QualityProfile(
        key="studio",
        label="Studio",
        min_depth=HI_RES_BITS,
        max_depth=None,
        min_rate=CD_RATE_HZ,
        max_rate=HI_RES_RATE_HZ - 1,
    ),
    QualityProfile(
        key="cd",
        label="CD quality",
        min_depth=16,
        max_depth=HI_RES_BITS - 1,
        min_rate=CD_RATE_HZ,
        max_rate=48000,
    ),
)


def classify_profile(bit_depth: int | None, sample_rate: int | None) -> str | None:
    if bit_depth is None or sample_rate is None:
        return None
    for perfil in QUALITY_PROFILES:
        if (
            bit_depth >= perfil.min_depth
            and (perfil.max_depth is None or bit_depth <= perfil.max_depth)
            and (sample_rate >= perfil.min_rate)
            and (perfil.max_rate is None or sample_rate <= perfil.max_rate)
        ):
            return perfil.key
    return None


def normalize_codec(codec: str | None) -> str | None:
    if not codec:
        return None
    limpio = codec.strip().lower()
    return limpio or None


def is_dsd(codec: str | None) -> bool:
    limpio = normalize_codec(codec)
    return limpio is not None and limpio.startswith("dsd_")


def classify_bitrate(bitrate: int | None) -> int | None:
    if bitrate is None or bitrate <= 0:
        return None
    kbps = bitrate / 1000
    for suelo in BITRATE_TIERS:
        if kbps >= suelo:
            return suelo
    return None


class Quality(StrEnum):
    LOSSLESS = "lossless"
    LOSSY = "lossy"
    UNKNOWN = "unknown"


_CODEC_TABLE_TIMEOUT_S = 10.0


class _SinTabla(Exception):
    pass


@lru_cache(maxsize=1)
def _codec_table(binario: str) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    try:
        return _tabla_de_ffmpeg(binario)
    except _SinTabla:
        return (_LOSSLESS_FALLBACK, _LOSSY_FALLBACK, _AMBIGUOUS_FALLBACK)


def _tabla_de_ffmpeg(
    binario: str,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    try:
        salida = subprocess.run(
            [binario, "-hide_banner", "-codecs"],
            capture_output=True,
            text=True,
            timeout=_CODEC_TABLE_TIMEOUT_S,
            check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError) as error:
        log.warning(
            "Could not ask ffmpeg which codecs are lossless (%s): falling back to the built-in list, which is smaller",
            type(error).__name__,
        )
        raise _SinTabla from error
    sin_perdida: set[str] = set()
    con_perdida: set[str] = set()
    ambiguos: set[str] = set()
    for linea in salida.splitlines():
        partes = linea.split()
        if len(partes) < 2 or len(partes[0]) != 6:
            continue
        banderas, nombre = (partes[0], partes[1])
        if "A" not in banderas:
            continue
        pierde = banderas[4] == "L"
        conserva = banderas[5] == "S"
        if pierde and conserva:
            ambiguos.add(nombre)
        elif conserva:
            sin_perdida.add(nombre)
        elif pierde:
            con_perdida.add(nombre)
    if not sin_perdida or not con_perdida:
        log.warning(
            "ffmpeg -codecs did not yield both lossless and lossy codecs: the output format changed, falling back to the built-in list"
        )
        raise _SinTabla
    return (frozenset(sin_perdida), frozenset(con_perdida), frozenset(ambiguos))


def classify_quality(
    codec: str | None, bit_depth: int | None
) -> tuple[Quality, bool | None]:
    limpio = normalize_codec(codec)
    if limpio is None:
        return (Quality.UNKNOWN, None)
    if is_dsd(limpio):
        return (Quality.LOSSLESS, True)
    sin_perdida, con_perdida, ambiguos = _codec_table(get_app_settings().ffmpeg_path)
    if limpio in ambiguos:
        return (Quality.UNKNOWN, None)
    if limpio in sin_perdida:
        if bit_depth is None:
            return (Quality.LOSSLESS, None)
        return (Quality.LOSSLESS, bit_depth >= HI_RES_BITS)
    if limpio in con_perdida:
        return (Quality.LOSSY, False)
    return (Quality.UNKNOWN, None)


class QualityBadge(StrEnum):
    HI_RES = "hi_res"
    STUDIO = "studio"
    CD = "cd"
    SUB_CD = "sub_cd"
    LOSSY_HIGH = "lossy_high"
    LOSSY = "lossy"
    LOSSY_LOW = "lossy_low"


def classify_badge(
    codec: str | None,
    bit_depth: int | None,
    sample_rate: int | None,
    bitrate: int | None,
) -> QualityBadge | None:
    grupo, _ = classify_quality(codec, bit_depth)
    if grupo is Quality.LOSSY:
        tramo = classify_bitrate(bitrate)
        if tramo == BITRATE_TIERS[-1]:
            return QualityBadge.LOSSY_LOW
        if tramo == BITRATE_TIERS[0]:
            return QualityBadge.LOSSY_HIGH
        return QualityBadge.LOSSY
    if is_dsd(codec):
        return QualityBadge.HI_RES
    if grupo is not Quality.LOSSLESS or bit_depth is None or sample_rate is None:
        return None
    perfil = classify_profile(bit_depth, sample_rate)
    if perfil is not None:
        return QualityBadge(perfil)
    if bit_depth < 16 or sample_rate < CD_RATE_HZ:
        return QualityBadge.SUB_CD
    return None


QUALITY_ORDER: tuple[QualityBadge, ...] = (
    QualityBadge.LOSSY_LOW,
    QualityBadge.LOSSY,
    QualityBadge.LOSSY_HIGH,
    QualityBadge.SUB_CD,
    QualityBadge.CD,
    QualityBadge.STUDIO,
    QualityBadge.HI_RES,
)


def quality_sort_key(
    codec: str | None,
    bit_depth: int | None,
    sample_rate: int | None,
    bitrate: int | None,
    *,
    by_class_only: bool = False,
) -> tuple[int, ...] | None:
    clase = classify_badge(codec, bit_depth, sample_rate, bitrate)
    if clase is None:
        return None
    rango = QUALITY_ORDER.index(clase)
    if by_class_only:
        return (rango,)
    return (rango, bit_depth or 0, sample_rate or 0, bitrate or 0)


async def warm_codec_table() -> bool:
    binario = get_app_settings().ffmpeg_path
    sin_perdida, _, _ = await asyncio.to_thread(_codec_table, binario)
    return sin_perdida is not _LOSSLESS_FALLBACK


def usable_duration(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    if isinstance(value, int):
        return value > 0
    return math.isfinite(value) and value > 0


def _as_float(value: object) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _as_int(value: object) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
