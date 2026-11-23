from __future__ import annotations
from enum import StrEnum
from app.core.settings_store import get_app_settings
from app.db.enums import CatalogStatus
from app.services.rutas import is_own_root


class World(StrEnum):
    LIDARR = "lidarr"
    OWN = "own"
    LOOSE = "loose"


def world_of(path: str, catalog_status: CatalogStatus) -> World:
    if is_own_root(path):
        return World.OWN
    if catalog_status is CatalogStatus.CATALOGED:
        return World.LIDARR
    return World.LOOSE


def in_lookup_scope(
    path: str, catalog_status: CatalogStatus, *, manual: bool = False
) -> bool:
    mundo = world_of(path, catalog_status)
    if mundo is World.OWN:
        return manual or get_app_settings().search_own_collection
    return mundo is World.LIDARR


def is_pending(path: str, catalog_status: CatalogStatus, *, searched: bool) -> bool:
    return not searched and in_lookup_scope(path, catalog_status)
