from __future__ import annotations
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from app.db.base import in_values
from app.services.rutas import is_under

__all__ = [
    "ALBUM_FOLDER",
    "LOOSE_IN_ARTIST",
    "OUTSIDE_LIBRARY",
    "Copy",
    "DuplicateVerdict",
    "Place",
    "classify",
    "place_of",
    "reported_groups",
    "usable_roots",
]
ALBUM_FOLDER = "album_folder"
LOOSE_IN_ARTIST = "loose_in_artist"
OUTSIDE_LIBRARY = "outside_library"


@dataclass(frozen=True, slots=True)
class Copy:
    file_id: int
    path_lower: str
    cataloged: bool


@dataclass(frozen=True, slots=True)
class Place:
    kind: str
    home: str | None = None


@dataclass(frozen=True, slots=True)
class DuplicateVerdict:
    reported: bool
    extra: int = 0
    spare: tuple[int, ...] = ()
    residence: tuple[tuple[int, str], ...] = ()
    finding: str | None = None


FINDING_CATALOGED_OUT_OF_PLACE = "cataloged_copy_out_of_place"
FINDINGS = (FINDING_CATALOGED_OUT_OF_PLACE,)


def _finding_for(copies: Sequence[Copy], places: dict[int, Place]) -> str | None:
    fuera_y_catalogada = any(
        (item.cataloged and places[item.file_id].home is None for item in copies)
    )
    dentro_sin_catalogar = any(
        (
            not item.cataloged and places[item.file_id].home is not None
            for item in copies
        )
    )
    if fuera_y_catalogada and dentro_sin_catalogar:
        return FINDING_CATALOGED_OUT_OF_PLACE
    return None


def place_of(copy: Copy, artist_roots: Sequence[str]) -> Place:
    return _place_in(copy, usable_roots(artist_roots))


def _place_in(copy: Copy, roots: tuple[str, ...]) -> Place:
    match = max(
        (root for root in roots if is_under(copy.path_lower, root, itself=False)),
        key=len,
        default=None,
    )
    if match is None:
        return Place(OUTSIDE_LIBRARY)
    rest = copy.path_lower[len(match) + 1 :]
    if "/" not in rest:
        return Place(LOOSE_IN_ARTIST)
    return Place(ALBUM_FOLDER, f"folder:{copy.path_lower.rsplit('/', 1)[0]}")


def usable_roots(artist_roots: Sequence[str]) -> tuple[str, ...]:
    clean = {
        root.rstrip("/")
        for root in artist_roots
        if root.startswith("/") and root.strip("/")
    }
    contained = set()
    for root in clean:
        parent = root.rsplit("/", 1)[0]
        while parent:
            if parent in clean:
                contained.add(parent)
            parent = parent.rsplit("/", 1)[0]
    return tuple((root for root in clean if root not in contained))


def classify(copies: Sequence[Copy], artist_roots: Sequence[str]) -> DuplicateVerdict:
    roots = usable_roots(artist_roots)
    if not roots:
        return DuplicateVerdict(
            reported=False,
            residence=tuple(((item.file_id, OUTSIDE_LIBRARY) for item in copies)),
        )
    places = {item.file_id: _place_in(item, roots) for item in copies}
    known_release = any((place.home for place in places.values()))
    taken: dict[str, Copy] = {}
    spare: list[int] = []
    for item in copies:
        place = places[item.file_id]
        if place.kind == LOOSE_IN_ARTIST:
            spare.append(item.file_id)
            continue
        if place.kind == OUTSIDE_LIBRARY and known_release:
            spare.append(item.file_id)
            continue
        key = place.home or _folder(item)
        sitting = taken.get(key)
        if sitting is None:
            taken[key] = item
            continue
        keeper = min((sitting, item), key=_keep_first)
        taken[key] = keeper
        spare.append(sitting.file_id if keeper is item else item.file_id)
    if copies and len(spare) == len(copies):
        stays = min(copies, key=_keep_first).file_id
        spare = [file_id for file_id in spare if file_id != stays]
    return DuplicateVerdict(
        reported=bool(spare),
        extra=len(spare),
        finding=_finding_for(copies, places),
        spare=tuple(spare),
        residence=tuple(((item.file_id, places[item.file_id].kind) for item in copies)),
    )


def _folder(copy: Copy) -> str:
    return copy.path_lower.rsplit("/", 1)[0]


def _keep_first(copy: Copy) -> tuple[bool, int, str, int]:
    return (not copy.cataloged, len(copy.path_lower), copy.path_lower, copy.file_id)


ReportedGroup = tuple[str, list[Any], DuplicateVerdict]


async def reported_groups(session: Any) -> list[ReportedGroup]:
    from sqlalchemy import func, select
    from app.db.enums import CatalogStatus, FileStatus
    from app.db.models import Artist, File

    repeated = list(
        await session.scalars(
            select(File.audio_hash)
            .where(File.status == FileStatus.PRESENT, File.audio_hash.is_not(None))
            .group_by(File.audio_hash)
            .having(func.count() > 1)
        )
    )
    if not repeated:
        return []
    rows = list(
        await session.scalars(
            select(File)
            .where(
                in_values(File.audio_hash, repeated), File.status == FileStatus.PRESENT
            )
            .order_by(File.path)
        )
    )
    artist_roots = list(
        await session.scalars(
            select(Artist.path_lower).where(Artist.path_lower.is_not(None))
        )
    )
    grouped: dict[str, list[Any]] = {}
    for row in rows:
        grouped.setdefault(row.audio_hash or "", []).append(row)
    reported = []
    for audio_hash, copies in grouped.items():
        verdict = classify(
            [
                Copy(
                    file_id=item.id,
                    path_lower=item.path_lower or "",
                    cataloged=item.catalog_status is CatalogStatus.CATALOGED,
                )
                for item in copies
            ],
            artist_roots,
        )
        if verdict.reported:
            reported.append((audio_hash, copies, verdict))
    return reported
