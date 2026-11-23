from __future__ import annotations
import os
import shutil
import struct
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
import mutagen
from mutagen.apev2 import APEv2File
from mutagen.flac import FLAC
from mutagen.id3 import ID3, TIT2, TPE1, USLT, ID3NoHeaderError
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4
from mutagen.oggopus import OggOpus
from mutagen.oggvorbis import OggVorbis
from mutagen.wave import WAVE
from app.core.registro import get_logger
from app.services.letra_incrustada import (
    is_junk,
    is_lyrics_key,
    shown_by_players,
    too_big,
)

log = get_logger("Tags")


class TagError(Exception):
    pass


class UnsupportedFile(TagError):
    pass


def write_artist_and_title(path: str | Path, *, artist: str, title: str) -> None:
    limpio_artista, limpio_titulo = (artist.strip(), title.strip())
    if not limpio_artista or not limpio_titulo:
        raise TagError("artist and title cannot be empty")
    try:
        archivo = mutagen.File(str(path), easy=True)
    except Exception as error:
        raise TagError(f"could not read the audio file: {error}") from error
    if archivo is None:
        raise TagError("the format of this file is not recognised")
    if isinstance(archivo, WAVE):
        _write_wave(Path(path), limpio_artista, limpio_titulo)
        log.info("Tags written: %s", Path(path).name)
        return
    if archivo.tags is None:
        archivo.add_tags()
    archivo["artist"] = limpio_artista
    archivo["title"] = limpio_titulo
    try:
        _save(archivo)
    except Exception as error:
        raise TagError(f"could not write the tags: {error}") from error
    log.info("Tags written: %s", Path(path).name)


_INFO_ARTIST, _INFO_TITLE = (b"IART", b"INAM")


def _write_wave(path: Path, artist: str, title: str) -> None:
    if "\x00" in artist or "\x00" in title:
        raise TagError("artist and title cannot carry a null character")
    try:
        original = path.read_bytes()
        audio_antes = _riff_data(original)
    except (OSError, TagError) as error:
        raise TagError(f"could not read the audio file: {error}") from error
    handle = tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
    )
    handle.close()
    copia = Path(handle.name)
    try:
        shutil.copyfile(path, copia)
        wav = WAVE(copia)
        if wav.tags is None:
            wav.add_tags()
        wav.tags.setall("TPE1", [TPE1(encoding=3, text=artist)])
        wav.tags.setall("TIT2", [TIT2(encoding=3, text=title)])
        _save(wav)
        datos = copia.read_bytes()
        copia.write_bytes(_with_info(datos, {_INFO_ARTIST: artist, _INFO_TITLE: title}))
        releido = WAVE(copia).tags
        datos = copia.read_bytes()
        info = _read_info(datos)
        coherentes = (
            str(releido.get("TPE1", "")) == artist
            and str(releido.get("TIT2", "")) == title
            and (info.get(_INFO_ARTIST) == artist)
            and (info.get(_INFO_TITLE) == title)
        )
        if not coherentes:
            raise TagError("the two tag sets of this WAV did not come out the same")
        if _riff_data(datos) != audio_antes:
            raise TagError("writing the tags would have changed the audio")
        os.replace(copia, path)
    except TagError as error:
        raise TagError(f"nothing was written: {error}") from error
    except Exception as error:
        raise TagError(
            f"nothing was written: could not write the tags: {error}"
        ) from error
    finally:
        copia.unlink(missing_ok=True)


def _riff_chunks(datos: bytes) -> list[tuple[bytes, bytes]]:
    if len(datos) < 12 or datos[:4] != b"RIFF" or datos[8:12] != b"WAVE":
        raise TagError("this is not a RIFF WAVE file")
    trozos: list[tuple[bytes, bytes]] = []
    pos = 12
    while pos + 8 <= len(datos):
        ident = datos[pos : pos + 4]
        (largo,) = struct.unpack("<I", datos[pos + 4 : pos + 8])
        if pos + 8 + largo > len(datos):
            raise TagError(f"the {ident!r} chunk runs past the end of the file")
        trozos.append((ident, datos[pos + 8 : pos + 8 + largo]))
        pos += 8 + largo + (largo & 1)
    return trozos


def _riff_data(datos: bytes) -> bytes:
    for ident, contenido in _riff_chunks(datos):
        if ident == b"data":
            return contenido
    raise TagError("this WAV has no audio data")


def _is_info(ident: bytes, contenido: bytes) -> bool:
    return ident == b"LIST" and contenido[:4] == b"INFO"


def _info_entries(contenido: bytes) -> list[tuple[bytes, bytes]]:
    campos: list[tuple[bytes, bytes]] = []
    pos = 4
    while pos + 8 <= len(contenido):
        ident = contenido[pos : pos + 4]
        (largo,) = struct.unpack("<I", contenido[pos + 4 : pos + 8])
        campos.append((ident, contenido[pos + 8 : pos + 8 + largo]))
        pos += 8 + largo + (largo & 1)
    return campos


def _read_info(datos: bytes) -> dict[bytes, str]:
    for ident, contenido in _riff_chunks(datos):
        if _is_info(ident, contenido):
            return {
                clave: texto.split(b"\x00", 1)[0].decode("utf-8", "replace")
                for clave, texto in _info_entries(contenido)
            }
    return {}


def _chunk(ident: bytes, contenido: bytes) -> bytes:
    return (
        ident
        + struct.pack("<I", len(contenido))
        + contenido
        + b"\x00" * (len(contenido) & 1)
    )


def _with_info(datos: bytes, valores: dict[bytes, str]) -> bytes:
    trozos = _riff_chunks(datos)

    def info(contenido: bytes | None) -> bytes:
        campos = _info_entries(contenido) if contenido else []
        nuevos = {
            clave: texto.encode("utf-8") + b"\x00" for clave, texto in valores.items()
        }
        quedan = [(c, nuevos.pop(c) if c in nuevos else t) for c, t in campos]
        quedan += list(nuevos.items())
        return b"INFO" + b"".join((_chunk(c, t) for c, t in quedan))

    cuerpo = b""
    puesto = False
    for ident, contenido in trozos:
        if _is_info(ident, contenido) and (not puesto):
            cuerpo += _chunk(b"LIST", info(contenido))
            puesto = True
        else:
            cuerpo += _chunk(ident, contenido)
    if not puesto:
        cuerpo += _chunk(b"LIST", info(None))
    return b"RIFF" + struct.pack("<I", len(cuerpo) + 4) + b"WAVE" + cuerpo


_VORBIS = (FLAC, OggVorbis, OggOpus)
_ID3 = (MP3, WAVE)
_MP4_LYRICS = "©lyr"
EMBEDDED_FORMATS = {
    "flac": "FLAC",
    "ogg": "Ogg",
    "opus": "Opus",
    "mp3": "MP3",
    "m4a": "M4A",
    "wav": "WAV",
}


@dataclass(frozen=True, slots=True)
class EmbeddedLyric:
    key: str
    text: str
    shown: bool = True


@dataclass(frozen=True, slots=True)
class LyricsRewrite:
    removed: tuple[EmbeddedLyric, ...] = ()
    written: bool = False

    @property
    def changed(self) -> bool:
        return bool(self.removed) or self.written


def read_embedded_lyrics(path: str | Path) -> list[EmbeddedLyric]:
    archivo = _open(path)
    return [campo for campo, _ in _fields(archivo)]


def rewrite_embedded_lyrics(
    path: str | Path,
    *,
    drop: Callable[[EmbeddedLyric], bool],
    new_text: str | None = None,
) -> LyricsRewrite:
    archivo = _open(path)
    campos = _fields(archivo)
    if any((too_big(campo.text) for campo, _ in campos)):
        raise UnsupportedFile("a lyrics field in this file is larger than any lyric")
    if new_text is not None and [campo.text for campo, _ in campos] == [new_text]:
        return LyricsRewrite()
    quitados = [(campo, ref) for campo, ref in campos if drop(campo)]
    quedan = [campo for campo, _ in campos if not drop(campo)]
    escribir = new_text is not None and [c.text for c in quedan] != [new_text]
    if escribir:
        quitados = list(campos)
    if not quitados and (not escribir):
        return LyricsRewrite()
    antes = os.stat(path)
    for campo, ref in quitados:
        _remove(archivo, campo, ref)
    if escribir:
        _write(archivo, new_text)
    try:
        _save(archivo)
    except Exception as error:
        raise TagError(f"could not write the tags: {error}") from error
    try:
        os.utime(path, ns=(antes.st_atime_ns, antes.st_mtime_ns))
    except OSError as error:
        log.warning("Could not restore the date of %s: %s", Path(path).name, error)
    log.info(
        "Embedded lyrics %s: %s", "replaced" if escribir else "removed", Path(path).name
    )
    return LyricsRewrite(
        removed=tuple((campo for campo, _ in quitados)), written=bool(escribir)
    )


def apply_embedded_policy(
    path: str | Path, *, policy: str, resolved: bool, lydarr_text: str | None
) -> LyricsRewrite:
    if policy == "keep":
        return LyricsRewrite()
    if not resolved:
        return rewrite_embedded_lyrics(path, drop=lambda campo: is_junk(campo.text))
    return rewrite_embedded_lyrics(
        path,
        drop=lambda _campo: True,
        new_text=lydarr_text if policy == "replace" else None,
    )


def _open(path: str | Path):
    if Path(path).suffix.lower().lstrip(".") not in EMBEDDED_FORMATS:
        raise UnsupportedFile("the lyrics inside this format are not touched")
    try:
        archivo = mutagen.File(str(path))
    except Exception as error:
        if isinstance(error, OSError) or isinstance(error.__cause__, OSError):
            raise TagError(f"could not read the audio file: {error}") from error
        raise UnsupportedFile(f"could not read the audio file: {error}") from error
    if not isinstance(archivo, (*_VORBIS, *_ID3, MP4)):
        raise UnsupportedFile("the lyrics inside this format are not touched")
    if archivo.tags is None:
        archivo.add_tags()
    return archivo


def _fields(archivo) -> list[tuple[EmbeddedLyric, object]]:
    campos: list[tuple[EmbeddedLyric, object]] = []
    if isinstance(archivo, _VORBIS):
        for clave in archivo.tags.keys():
            if is_lyrics_key(clave):
                for texto in archivo.tags[clave]:
                    campo = EmbeddedLyric(clave, texto, shown_by_players(clave))
                    campos.append((campo, clave))
    elif isinstance(archivo, _ID3):
        for marco in archivo.tags.getall("USLT"):
            campos.append((EmbeddedLyric("USLT", marco.text), marco.HashKey))
        for marco in archivo.tags.getall("TXXX"):
            if is_lyrics_key(marco.desc):
                texto = "\n".join((str(t) for t in marco.text))
                campo = EmbeddedLyric(
                    f"TXXX:{marco.desc}", texto, shown_by_players(marco.desc)
                )
                campos.append((campo, marco.HashKey))
    else:
        for texto in archivo.tags.get(_MP4_LYRICS, []):
            campos.append((EmbeddedLyric(_MP4_LYRICS, texto), _MP4_LYRICS))
    return campos


def _remove(archivo, campo: EmbeddedLyric, ref: object) -> None:
    if isinstance(archivo, _ID3):
        archivo.tags.pop(ref, None)
        return
    clave = str(ref)
    if clave not in archivo.tags:
        return
    restantes = [texto for texto in archivo.tags[clave] if texto != campo.text]
    if restantes:
        archivo.tags[clave] = restantes
    else:
        del archivo.tags[clave]


def _write(archivo, texto: str) -> None:
    if isinstance(archivo, _VORBIS):
        archivo.tags["LYRICS"] = [texto]
    elif isinstance(archivo, _ID3):
        archivo.tags.add(USLT(encoding=3, lang="XXX", desc="", text=texto))
    else:
        archivo.tags[_MP4_LYRICS] = [texto]


def _id3_version(archivo) -> int | None:
    version = getattr(archivo.tags, "version", None)
    if version is not None:
        return version[1]
    try:
        return ID3(archivo.filename).version[1]
    except ID3NoHeaderError:
        return None


def _save(archivo) -> None:

    def conservar(info) -> int:
        return info.padding if info.padding >= 0 else info.get_default_padding()

    if isinstance(archivo, _ID3):
        version = _id3_version(archivo)
        archivo.save(v2_version=version if version in (3, 4) else 4, padding=conservar)
        return
    if isinstance(archivo, APEv2File):
        archivo.save()
        return
    archivo.save(padding=conservar)


__all__ = [
    "EmbeddedLyric",
    "apply_embedded_policy",
    "LyricsRewrite",
    "TagError",
    "read_embedded_lyrics",
    "rewrite_embedded_lyrics",
    "write_artist_and_title",
]
