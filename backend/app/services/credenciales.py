from __future__ import annotations
from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from app.core.settings_store import URL_FIELDS

CREDENTIAL_MASK = "********"
MASKED_SECRETS: frozenset[str] = frozenset({"lidarr_api_key", "plex_token"})
MASKED_URLS: frozenset[str] = URL_FIELDS | {"update_check_url"}
CREDENTIAL_OF: dict[str, str] = {
    "lidarr_url": "lidarr_api_key",
    "plex_url": "plex_token",
}


def address(url: str) -> tuple[str, str, int | None, str]:
    partes = urlsplit(url.strip())
    esquema = partes.scheme.lower()
    try:
        puerto = partes.port
    except ValueError:
        puerto = None
    if puerto is None:
        puerto = {"http": 80, "https": 443}.get(esquema)
    return (esquema, partes.hostname or "", puerto, partes.path.rstrip("/"))


def same_address(una: str, otra: str) -> bool:
    return address(una) == address(otra)


class BorrowedCredential(ValueError):
    pass


def _partes(url: str) -> tuple[str, str]:
    partes = urlsplit(url.strip())
    credencial, arroba, host = partes.netloc.rpartition("@")
    sin = urlunsplit(
        (partes.scheme, host, partes.path.rstrip("/"), partes.query, partes.fragment)
    )
    return (credencial if arroba else "", sin)


def _url_enmascarada(url: str) -> str:
    credencial, _sin = _partes(url)
    if not credencial:
        return url
    partes = urlsplit(url)
    host = partes.netloc.rpartition("@")[2]
    return urlunsplit((partes.scheme, f"{CREDENTIAL_MASK}@{host}", *partes[2:]))


def masked(key: str, value: Any) -> Any:
    if key in MASKED_SECRETS:
        return CREDENTIAL_MASK if isinstance(value, str) and value else value
    if key in MASKED_URLS:
        if isinstance(value, str):
            return _url_enmascarada(value)
        if isinstance(value, Iterable):
            return [
                _url_enmascarada(url) if isinstance(url, str) else url for url in value
            ]
    return value


def _url_con_lo_guardado(url: str, guardadas: Iterable[str]) -> str:
    credencial, _sin = _partes(url)
    if credencial != CREDENTIAL_MASK:
        return url
    for guardada in guardadas:
        suya, _sin_suya = _partes(guardada)
        if suya and same_address(guardada, url):
            return guardada
    raise BorrowedCredential(
        "A saved user and password only go to the server they were saved with. Type them again to use them with this address."
    )


def _guardadas(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    return [url for url in value or () if isinstance(url, str)]


def unmasked(key: str, value: Any, saved: Any) -> Any:
    if key in MASKED_SECRETS:
        return saved if value == CREDENTIAL_MASK else value
    if key in MASKED_URLS:
        guardadas = _guardadas(saved)
        if isinstance(value, str):
            return _url_con_lo_guardado(value, guardadas)
        if isinstance(value, list):
            return [
                _url_con_lo_guardado(url, guardadas) if isinstance(url, str) else url
                for url in value
            ]
    return value


def secret_for(url: str, secret: str, saved_url: str, saved_secret: str) -> str:
    if secret.strip() != CREDENTIAL_MASK:
        return secret
    if not same_address(url, saved_url):
        raise BorrowedCredential(
            "The saved key only goes to the saved address. Type it again to test another address."
        )
    return saved_secret


def borrowed_on_save(changes: Mapping[str, Any], saved: Any) -> str | None:
    for campo_url, campo_secreto in CREDENTIAL_OF.items():
        if campo_url not in changes or campo_secreto in changes:
            continue
        guardado = str(getattr(saved, campo_secreto, "") or "")
        if guardado and (
            not same_address(
                str(changes[campo_url] or ""), str(getattr(saved, campo_url, "") or "")
            )
        ):
            return f"{campo_secreto}: the saved one only goes to the saved address. Type it again to use it with this one."
    return None


def guard_on_save(changes: Mapping[str, Any], saved: Any) -> str | None:
    for clave in MASKED_SECRETS & set(changes):
        if changes[clave] == CREDENTIAL_MASK:
            return f"{clave}: a masked value cannot be saved. Type it again."
    for clave in MASKED_URLS & set(changes):
        valor = changes[clave]
        urls = valor if isinstance(valor, list | tuple) else [valor]
        if any((isinstance(u, str) and _partes(u)[0] == CREDENTIAL_MASK for u in urls)):
            return (
                f"{clave}: a masked user and password cannot be saved. Type them again."
            )
    return borrowed_on_save(changes, saved)


def unmask_changes(changes: Mapping[str, Any], saved: Any) -> dict[str, Any]:
    return {
        key: unmasked(key, value, getattr(saved, key, None))
        for key, value in changes.items()
        if not (key in MASKED_SECRETS and value == CREDENTIAL_MASK)
    }
