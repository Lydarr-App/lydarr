from __future__ import annotations
import asyncio
import contextlib
import os
import re
import secrets
import stat
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from app.core.config import get_settings
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings
from app.services.audio import (
    SOLO_ARCHIVOS_LOCALES,
    Quality,
    classify_quality,
    is_dsd,
    normalize_codec,
)

log = get_logger("Transcoder")
_NO_REPRODUCIBLES = frozenset(
    {"ape", "alac", "wavpack", "wmav1", "wmav2", "wmapro", "wmalossless"}
)
_ETIQUETAS = {
    "ape": "APE",
    "alac": "ALAC",
    "wavpack": "WavPack",
    "wmav1": "WMA",
    "wmav2": "WMA",
    "wmapro": "WMA Pro",
    "wmalossless": "WMA Lossless",
}
_HASH = re.compile("[0-9a-f]{32}")


class ColaLlena(Exception):
    pass


@dataclass(frozen=True)
class Destino:
    nombre: str
    etiqueta: str
    extension: str
    media_type: str
    formato: str


FLAC = Destino("flac", "FLAC", "flac", "audio/flac", "flac")
FLAC_DSD = Destino("flac-dsd", "FLAC", "flac", "audio/flac", "flac")
OPUS = Destino("opus", "Opus", "opus", "audio/ogg", "ogg")


def needs_conversion(codec: str | None) -> bool:
    limpio = normalize_codec(codec)
    if limpio is None:
        return False
    return (
        limpio in _NO_REPRODUCIBLES
        or is_dsd(limpio)
        or (limpio.startswith("pcm_") and limpio.endswith("be"))
    )


def destination(codec: str | None) -> Destino:
    if is_dsd(codec):
        return FLAC_DSD
    calidad, _ = classify_quality(codec, None)
    return OPUS if calidad is Quality.LOSSY else FLAC


def source_label(codec: str | None) -> str:
    limpio = normalize_codec(codec) or ""
    if is_dsd(limpio):
        return "DSD"
    if limpio.startswith("pcm_") and limpio.endswith("be"):
        return "AIFF"
    return _ETIQUETAS.get(limpio, limpio.upper() or "audio")


def _argumentos(destino: Destino, bitrate: int | None) -> list[str]:
    if destino is FLAC_DSD:
        return [
            "-af",
            "aresample=88200",
            "-sample_fmt",
            "s32",
            "-bits_per_raw_sample",
            "24",
            "-c:a",
            "flac",
        ]
    if destino is OPUS:
        tope = get_app_settings().transcode_opus_max_kbps
        kbps = min(tope, bitrate // 1000) if bitrate else tope
        return ["-c:a", "libopus", "-b:a", f"{max(kbps, 32)}k"]
    return ["-c:a", "flac"]


@dataclass(eq=False)
class _Copia:
    clave: str
    origen: str
    destino: Destino
    bitrate: int | None
    duracion: float | None
    abrir: Callable[[], int] | None
    prestamos: dict[str, float] = field(default_factory=dict)
    estado: str = "queued"
    proceso: asyncio.subprocess.Process | None = None

    @property
    def ruta(self) -> Path:
        return carpeta() / f"{self.clave}.{self.destino.extension}"

    @property
    def parcial(self) -> Path:
        return carpeta() / f"{self.clave}.part"


@dataclass(frozen=True)
class Estado:
    mode: str
    source: str
    target: str
    lease: str | None = None
    queue_position: int | None = None
    eta_s: float | None = None


_copias: dict[str, _Copia] = {}
_prestamos: dict[str, str] = {}
_cola: deque[_Copia] = deque()
_en_curso: _Copia | None = None
_turno: asyncio.Event | None = None
_trabajador: asyncio.Task[None] | None = None
_barrendero: asyncio.Task[None] | None = None
_ritmo: float | None = None


def carpeta() -> Path:
    return get_settings().transcoded_dir


def _clave(audio_hash: str, destino: Destino) -> str:
    if not _HASH.fullmatch(audio_hash):
        raise ValueError("not an audio hash")
    return f"{audio_hash}-{destino.nombre}"


def empty_folder() -> int:
    raiz = carpeta()
    try:
        info = os.lstat(raiz)
    except FileNotFoundError:
        return 0
    if not stat.S_ISDIR(info.st_mode):
        log.error("Transcoding folder %s is not a folder; nothing was deleted", raiz)
        return 0
    borrados = 0
    for entrada in os.scandir(raiz):
        with contextlib.suppress(FileNotFoundError, IsADirectoryError):
            os.unlink(entrada.path)
            borrados += 1
    return borrados


def _preparar_carpeta() -> None:
    raiz = carpeta()
    raiz.mkdir(mode=448, parents=True, exist_ok=True)
    if raiz.is_symlink():
        raise OSError(f"{raiz} is a link")


def _vence() -> float:
    return time.monotonic() + get_app_settings().transcode_lease_s


def _estado(copia: _Copia, prestamo: str | None) -> Estado:
    posicion = None
    eta = None
    if copia.estado == "queued":
        posicion = _cola.index(copia) + (_en_curso is not None)
    if copia.estado in {"queued", "converting"} and _ritmo and copia.duracion:
        eta = round(_ritmo * copia.duracion, 1)
    return Estado(
        mode=copia.estado,
        source=copia.origen,
        target=copia.destino.etiqueta,
        lease=prestamo,
        queue_position=posicion,
        eta_s=eta,
    )


def request(
    *,
    audio_hash: str,
    codec: str | None,
    bitrate: int | None,
    duration: float | None,
    open_source: Callable[[], int],
    force: bool = False,
) -> Estado:
    if not force and (not needs_conversion(codec)):
        return Estado(mode="direct", source=source_label(codec), target="")
    destino = destination(codec)
    clave = _clave(audio_hash, destino)
    copia = _copias.get(clave)
    if copia is not None and copia.estado == "failed":
        _olvidar(copia)
        copia = None
    if copia is None:
        if len(_copias) >= get_app_settings().transcode_max_copies:
            raise ColaLlena
        copia = _Copia(
            clave=clave,
            origen=source_label(codec),
            destino=destino,
            bitrate=bitrate,
            duracion=duration,
            abrir=open_source,
        )
        _copias[clave] = copia
        _cola.append(copia)
        _arrancar().set()
    prestamo = secrets.token_urlsafe(16)
    copia.prestamos[prestamo] = _vence()
    _prestamos[prestamo] = clave
    return _estado(copia, prestamo)


def renew(prestamo: str) -> Estado | None:
    clave = _prestamos.get(prestamo)
    copia = _copias.get(clave) if clave else None
    if copia is None or prestamo not in copia.prestamos:
        return None
    copia.prestamos[prestamo] = _vence()
    return _estado(copia, prestamo)


async def release(prestamo: str) -> None:
    clave = _prestamos.pop(prestamo, None)
    copia = _copias.get(clave) if clave else None
    if copia is None:
        return
    copia.prestamos.pop(prestamo, None)
    if not copia.prestamos:
        await _retirar(copia)


def _vigente(copia: _Copia) -> bool:
    return _copias.get(copia.clave) is copia


def _olvidar(copia: _Copia) -> None:
    _copias.pop(copia.clave, None)
    for prestamo in list(copia.prestamos):
        _prestamos.pop(prestamo, None)
    copia.prestamos.clear()
    with contextlib.suppress(ValueError):
        _cola.remove(copia)


async def _matar(copia: _Copia) -> None:
    proceso = copia.proceso
    if proceso is None:
        return
    if proceso.returncode is None:
        with contextlib.suppress(ProcessLookupError):
            proceso.kill()
    plazo = get_app_settings().shutdown_grace_s
    try:
        await asyncio.wait_for(proceso.wait(), plazo)
    except TimeoutError:
        log.warning(
            "Converting %s: ffmpeg did not stop within %.0f s; cleaning up anyway",
            copia.clave,
            plazo,
        )


async def _borrar(copia: _Copia) -> None:
    for ruta in (copia.parcial, copia.ruta):
        with contextlib.suppress(FileNotFoundError):
            await asyncio.to_thread(os.unlink, ruta)


async def _retirar(copia: _Copia) -> None:
    _olvidar(copia)
    await _matar(copia)
    if copia.clave in _copias:
        return
    await _borrar(copia)


def ready_copy(audio_hash: str | None) -> tuple[Path, str] | None:
    if not audio_hash:
        return None
    for copia in _copias.values():
        if copia.clave.startswith(f"{audio_hash}-") and copia.estado == "ready":
            return (copia.ruta, copia.destino.media_type)
    return None


def _arrancar() -> asyncio.Event:
    global _trabajador, _turno
    if _trabajador is None or _trabajador.done():
        _turno = asyncio.Event()
        _trabajador = asyncio.create_task(_trabajar(_turno))
    assert _turno is not None
    return _turno


async def _trabajar(turno: asyncio.Event) -> None:
    global _en_curso
    while True:
        while not _cola:
            turno.clear()
            await turno.wait()
        copia = _en_curso = _cola.popleft()
        copia.estado = "converting"
        try:
            await _convertir(copia)
        except Exception:
            log.exception("Converting %s failed", copia.clave)
            copia.estado = "failed"
        finally:
            _en_curso = None
            if copia.estado != "ready":
                await _matar(copia)
                with contextlib.suppress(FileNotFoundError):
                    await asyncio.to_thread(os.unlink, copia.parcial)


async def _convertir(copia: _Copia) -> None:
    global _ritmo
    ajustes = get_app_settings()
    abrir, copia.abrir = (copia.abrir, None)
    if abrir is None:
        copia.estado = "failed"
        return
    await asyncio.to_thread(_preparar_carpeta)
    fd = await asyncio.to_thread(abrir)
    inicio = time.monotonic()
    try:
        copia.proceso = await asyncio.create_subprocess_exec(
            ajustes.ffmpeg_path,
            "-nostdin",
            "-hide_banner",
            "-v",
            "error",
            "-y",
            *SOLO_ARCHIVOS_LOCALES,
            "-i",
            f"file:/proc/self/fd/{fd}",
            "-map",
            "0:a:0",
            "-map_metadata",
            "-1",
            *_argumentos(copia.destino, copia.bitrate),
            "-f",
            copia.destino.formato,
            f"file:{copia.parcial}",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
            pass_fds=(fd,),
        )
    finally:
        os.close(fd)
    if not _vigente(copia):
        return
    log.info(
        "Converting %s, %s to %s", copia.clave, copia.origen, copia.destino.etiqueta
    )
    try:
        _, error = await asyncio.wait_for(
            copia.proceso.communicate(), timeout=ajustes.transcode_timeout_s
        )
    except TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            copia.proceso.kill()
        await copia.proceso.wait()
        log.warning(
            "Converting %s took longer than %d s and was stopped",
            copia.clave,
            ajustes.transcode_timeout_s,
        )
        copia.estado = "failed"
        return
    if copia.proceso.returncode != 0:
        log.warning(
            "Converting %s failed: %s",
            copia.clave,
            error.decode(errors="replace").strip()[-300:] or "no reason given",
        )
        copia.estado = "failed"
        return
    await asyncio.to_thread(os.replace, copia.parcial, copia.ruta)
    tardo = time.monotonic() - inicio
    if copia.duracion:
        _ritmo = tardo / copia.duracion
    copia.estado = "ready"
    log.info("Converted %s in %.1f s", copia.clave, tardo)


async def release_expired() -> None:
    ahora = time.monotonic()
    for copia in list(_copias.values()):
        for prestamo in [p for p, hasta in copia.prestamos.items() if hasta <= ahora]:
            await release(prestamo)


async def _barrer() -> None:
    while True:
        await asyncio.sleep(max(1.0, get_app_settings().transcode_lease_s / 4))
        await release_expired()


async def start() -> None:
    global _barrendero
    borrados = await asyncio.to_thread(empty_folder)
    if borrados:
        log.info("Deleted %d leftover transcoded copies", borrados)
    _barrendero = asyncio.create_task(_barrer())


async def stop() -> None:
    global _barrendero, _trabajador, _turno, _en_curso
    for tarea in (_barrendero, _trabajador):
        if tarea is not None:
            tarea.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await tarea
    _barrendero = _trabajador = _turno = None
    _en_curso = None
    for copia in list(_copias.values()):
        await _retirar(copia)
    _cola.clear()
    await asyncio.to_thread(empty_folder)
