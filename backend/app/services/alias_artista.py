from __future__ import annotations
import unicodedata
from collections.abc import Sequence
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings
from app.db.enums import AliasSource
from app.db.models import ArtistAlias
from app.services.normalizacion import normalize_text

log = get_logger("Aliases")
_LARGO = ArtistAlias.__table__.c.alias.type.length
_PROHIBIDAS = frozenset({"Cc", "Cs", "Zl", "Zp"})
_DIRECCION = frozenset(map(chr, [*range(8234, 8239), *range(8294, 8298)]))


class AliasError(ValueError):
    pass


def _limpio(valor: str, campo: str) -> tuple[str, str]:
    texto = (valor or "").strip()
    if not texto:
        raise AliasError(f"The {campo} cannot be empty.")
    if len(texto) > _LARGO:
        raise AliasError(f"The {campo} is longer than {_LARGO} characters.")
    if any((unicodedata.category(c) in _PROHIBIDAS or c in _DIRECCION for c in texto)):
        raise AliasError(
            f"The {campo} cannot contain line breaks, control characters or text direction marks."
        )
    norma = normalize_text(texto)
    if not norma:
        raise AliasError(f"The {campo} has no letters or digits Lydarr can compare.")
    return (texto, norma)


def usable_name(valor: str) -> bool:
    try:
        _limpio(valor, "alias")
    except AliasError:
        return False
    return True


async def aliases_for(session: AsyncSession, artist: str) -> list[str]:
    norma = normalize_text(artist or "")
    if not norma:
        return []
    filas = await session.scalars(
        select(ArtistAlias)
        .where(ArtistAlias.artist_norm == norma)
        .order_by(ArtistAlias.source != AliasSource.MANUAL, ArtistAlias.id)
        .limit(get_app_settings().artist_aliases_max)
    )
    return [fila.alias for fila in filas]


async def add_alias(
    session: AsyncSession,
    artist: str,
    alias: str,
    *,
    source: AliasSource = AliasSource.MANUAL,
) -> ArtistAlias:
    artista, artista_norma = _limpio(artist, "artist")
    texto, norma = _limpio(alias, "alias")
    if norma == artista_norma:
        raise AliasError("The alias is the same name as the artist.")
    fila = await session.scalar(
        select(ArtistAlias).where(
            ArtistAlias.artist_norm == artista_norma, ArtistAlias.alias_norm == norma
        )
    )
    if fila is not None:
        if source is AliasSource.MANUAL and fila.source is not AliasSource.MANUAL:
            fila.source = AliasSource.MANUAL
        return fila
    tope = get_app_settings().artist_aliases_max
    ya = await session.scalar(
        select(func.count())
        .select_from(ArtistAlias)
        .where(ArtistAlias.artist_norm == artista_norma)
    )
    if (ya or 0) >= tope:
        raise AliasError(
            f"{artista} already has {tope} other names, the most Lydarr tries. Remove one first, or raise Most aliases per artist in Settings, Matching."
        )
    fila = ArtistAlias(
        artist=artista,
        artist_norm=artista_norma,
        alias=texto,
        alias_norm=norma,
        source=source,
    )
    session.add(fila)
    await session.flush()
    log.info("Alias added (%s): %s is also %s", source.value, artista, texto)
    return fila


async def remove_alias(session: AsyncSession, alias_id: int) -> ArtistAlias | None:
    fila = await session.get(ArtistAlias, alias_id)
    if fila is None:
        return None
    await session.delete(fila)
    log.info("Alias removed: %s is no longer %s", fila.artist, fila.alias)
    return fila


async def all_aliases(session: AsyncSession) -> Sequence[ArtistAlias]:
    filas = await session.scalars(
        select(ArtistAlias).order_by(
            ArtistAlias.artist_norm,
            ArtistAlias.source != AliasSource.MANUAL,
            ArtistAlias.id,
        )
    )
    return filas.all()
