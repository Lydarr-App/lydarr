from __future__ import annotations
import asyncio
import os
from dataclasses import dataclass, field
from app.clients.lidarr import CIRCUIT_NAME as LIDARR_CIRCUIT
from app.clients.lidarr import LidarrClient, LidarrError
from app.core.circuito import get_circuit
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings, is_configured
from app.services.rutas import (
    local_roots,
    own_roots_apart,
    path_key,
    root_unavailable,
    translation_pairs,
)

log = get_logger("DiskSpace")


@dataclass
class Audit:
    free: int | None
    total: int | None
    same_disk: bool


@dataclass
class Root:
    path: str
    own: bool
    unavailable: str | None = None
    disk_total: int | None = None
    lidarr: Audit | None = None


@dataclass
class Disk:
    free: int
    total: int
    roots: list[Root] = field(default_factory=list)


@dataclass
class DiskSpace:
    disks: list[Disk]
    unavailable: list[Root]
    audited: bool


def _medir(raices: list[Root]) -> tuple[list[Disk], list[Root]]:
    por_disco: dict[object, Disk] = {}
    caidas: list[Root] = []
    for raiz in raices:
        motivo = root_unavailable(raiz.path, empty_is_down=not raiz.own)
        if motivo is None:
            try:
                datos = os.statvfs(raiz.path)
            except OSError as error:
                motivo = f"its disk space could not be read: {error}"
        if motivo is not None:
            raiz.unavailable = motivo
            caidas.append(raiz)
            continue
        clave: object = datos.f_fsid or ("sin-fsid", raiz.path)
        disco = por_disco.get(clave)
        if disco is None:
            disco = por_disco[clave] = Disk(
                free=datos.f_bavail * datos.f_frsize,
                total=datos.f_blocks * datos.f_frsize,
            )
        raiz.disk_total = disco.total
        disco.roots.append(raiz)
    return (list(por_disco.values()), caidas)


async def _auditar(raices: list[Root]) -> bool:
    if not is_configured() or get_circuit(LIDARR_CIRCUIT).known_down:
        return False
    try:
        async with LidarrClient(
            timeout=get_app_settings().lidarr_probe_timeout_s, retries=0
        ) as lidarr:
            de_lidarr = await lidarr.get_root_folders()
    except (LidarrError, ValueError) as error:
        log.info("Disk space not audited against Lidarr: %s", error)
        return False
    except Exception:
        log.exception("Disk space not audited against Lidarr: unexpected failure")
        return False
    por_ruta = {path_key(r.path): r for r in de_lidarr}
    for raiz in raices:
        suya = por_ruta.get(path_key(raiz.path))
        if suya is None:
            continue
        raiz.lidarr = Audit(
            free=suya.free_space,
            total=suya.total_space,
            same_disk=suya.total_space is None or suya.total_space == raiz.disk_total,
        )
    return True


_en_curso: asyncio.Future[tuple[list[Disk], list[Root]]] | None = None


def _raices_y_medida(de_lidarr: set[str]) -> tuple[list[Disk], list[Root]]:
    raices = [
        Root(path=ruta, own=False)
        for ruta in local_roots()
        if path_key(ruta) in de_lidarr
    ] + [Root(path=ruta, own=True) for ruta in own_roots_apart()]
    return _medir(raices)


async def disk_space() -> DiskSpace:
    global _en_curso
    if _en_curso is None or _en_curso.done():
        de_lidarr = {path_key(destino) for _origen, destino in translation_pairs()}
        _en_curso = asyncio.ensure_future(
            asyncio.to_thread(_raices_y_medida, de_lidarr)
        )
    discos, caidas = await asyncio.shield(_en_curso)
    auditada = await _auditar([r for d in discos for r in d.roots])
    return DiskSpace(disks=discos, unavailable=caidas, audited=auditada)
