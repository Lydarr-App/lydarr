from __future__ import annotations
import asyncio
import os
from pathlib import Path
from typing import Annotated, Any
from fastapi import APIRouter, Body, HTTPException, status
from app.api.deps import presence_or_409
from app.core.registro import get_logger
from app.services import presencia
from app.services.descartes import collection_root
from app.services.rutas import (
    PathValidationError,
    own_folder_offerable,
    validate_within_root,
)

router = APIRouter(prefix="/folders", tags=["folders"])
log = get_logger("Browser")
_MAX_ENTRIES = 500


def _library_root() -> Path:
    raiz = collection_root()
    if raiz is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "There is no collection folder yet. Add one in Settings, Library, Your own folders.",
        )
    return Path(raiz)


@router.get("", summary="Subfolders of a path")
async def browse(path: str | None = None, scope: str = "library") -> dict[str, Any]:
    if scope == "system":
        return await _browse_system(path)
    if scope == "own":
        return await _browse_own()
    root = _library_root()
    target = await asyncio.to_thread(_resolve, path, root)
    hay = await asyncio.to_thread(presence_or_409, target, "That folder cannot be read")
    if hay is not presencia.Presence.DIR:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That folder does not exist")
    entries, truncated = await asyncio.to_thread(_list_folders, target)
    return {
        "root": str(root),
        "path": str(target),
        "parent": str(target.parent) if target != root.resolve() else None,
        "truncated": truncated,
        "items": entries,
    }


async def _browse_system(path: str | None) -> dict[str, Any]:
    if not path:
        montajes = await asyncio.to_thread(_mount_points)
        return {
            "root": "/",
            "path": "/",
            "parent": None,
            "truncated": False,
            "items": montajes,
        }
    if chr(0) in path:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid path")
    try:
        target = await asyncio.to_thread(lambda: Path(path).resolve())
        hay = await asyncio.to_thread(
            presence_or_409, target, "That folder cannot be read"
        )
    except OSError as error:
        log.warning("Could not reach %r while browsing: %r", path, str(error))
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "That folder does not exist"
        ) from error
    if hay is not presencia.Presence.DIR:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That folder does not exist")
    entries, truncated = await asyncio.to_thread(_list_folders, target)
    return {
        "root": "/",
        "path": str(target),
        "parent": str(target.parent) if target != Path("/") else None,
        "truncated": truncated,
        "items": entries,
    }


async def _browse_own() -> dict[str, Any]:

    def libres() -> list[dict[str, Any]]:
        return [m for m in _mounts() if own_folder_offerable(m["path"])]

    return {
        "root": "/",
        "path": "/",
        "parent": None,
        "truncated": False,
        "items": await asyncio.to_thread(libres),
    }


def _mount_points() -> list[dict[str, Any]]:
    vistos = _mounts()
    if vistos:
        return vistos
    raiz, _ = _list_folders(Path("/"))
    return [{"name": item["path"], "path": item["path"]} for item in raiz]


def _mounts() -> list[dict[str, Any]]:
    ignorados = {
        "proc",
        "sysfs",
        "devtmpfs",
        "devpts",
        "tmpfs",
        "cgroup",
        "cgroup2",
        "securityfs",
        "pstore",
        "bpf",
        "debugfs",
        "tracefs",
        "configfs",
        "fusectl",
        "mqueue",
        "hugetlbfs",
        "autofs",
        "binfmt_misc",
        "efivarfs",
        "ramfs",
        "rpc_pipefs",
        "nsfs",
        "squashfs",
        "overlay",
    }
    vistos: list[dict[str, Any]] = []
    try:
        with open("/proc/mounts", encoding="utf-8", errors="replace") as archivo:
            for linea in archivo:
                partes = linea.split()
                if len(partes) < 3 or partes[2] in ignorados:
                    continue
                punto = partes[1].replace("\\040", " ")
                if (
                    punto == "/"
                    or presencia.presence(punto) is not presencia.Presence.DIR
                ):
                    continue
                if any((item["path"] == punto for item in vistos)):
                    continue
                vistos.append({"name": punto, "path": punto})
    except OSError:
        log.warning("Could not read /proc/mounts")
    return vistos


@router.post("", summary="Create a subfolder in the library")
async def create(payload: Annotated[dict[str, str], Body()]) -> dict[str, Any]:
    root = _library_root()
    parent = await asyncio.to_thread(_resolve, payload.get("path"), root)
    name = (payload.get("name") or "").strip()
    if not name or name in {".", ".."} or "/" in name or ("\\" in name):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid folder name")
    target = parent / name
    try:
        await asyncio.to_thread(validate_within_root, target, root=root)
    except PathValidationError as error:
        log.error("Refusing to create a folder outside the library: %r", str(error))
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from error
    try:
        await asyncio.to_thread(target.mkdir, parents=False, exist_ok=True)
    except OSError as error:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Could not create the folder: {error}"
        ) from error
    log.info("Folder created from the interface: %s", target)
    return {"path": str(target)}


def _resolve(path: str | None, root: Path) -> Path:
    if not path:
        try:
            return root.resolve()
        except OSError as error:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                f"The library root is not reachable: {error}",
            ) from error
    try:
        return validate_within_root(path, root=root)
    except PathValidationError as error:
        log.warning("Rejected browse path: %r", str(error))
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "That folder does not exist"
        ) from error


def _list_folders(target: Path) -> tuple[list[dict[str, Any]], bool]:
    found: list[dict[str, Any]] = []
    truncated = False
    try:
        with os.scandir(target) as entries:
            for entry in entries:
                if len(found) >= _MAX_ENTRIES:
                    truncated = True
                    break
                if entry.is_dir(follow_symlinks=False) and (
                    not entry.name.startswith(".")
                ):
                    found.append(
                        {"name": entry.name, "path": str(Path(target) / entry.name)}
                    )
    except OSError as error:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, f"Could not read that folder: {error}"
        ) from error
    found.sort(key=lambda item: str(item["name"]).lower())
    return (found, truncated)
