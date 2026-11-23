from __future__ import annotations
from sqlalchemy import exists, select
from sqlalchemy.sql.elements import ColumnElement
from app.db.models import Album, Artist, Track


def album_in_catalog() -> ColumnElement[bool]:
    return exists(
        select(Track.id).where(Track.album_id == Album.id, Track.in_catalog.is_(True))
    )


def artist_in_catalog() -> ColumnElement[bool]:
    return Artist.in_catalog.is_(True)
