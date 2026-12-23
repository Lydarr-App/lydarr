from __future__ import annotations
from typing import Any, Self
import httpx
from app.clients.salida import outbound_options
from app.core.circuito import CircuitBreaker, get_circuit
from app.core.registro import get_logger
from app.core.settings_store import get_app_settings

log = get_logger("PlexClient")
CIRCUIT_NAME = "plex"


def _texto(valor: object) -> str | None:
    return valor if isinstance(valor, str) else None


def _lista(valor: object) -> list[Any]:
    return valor if isinstance(valor, list) else []


class PlexError(Exception):
    pass


class PlexUnavailable(PlexError):
    pass


_NO_ES_PLEX = "That address did not answer like Plex. Check the Plex address."


def _numero(valor: object) -> str:
    texto = str(valor)
    if not (texto.isascii() and texto.isdigit()):
        raise PlexError(_NO_ES_PLEX)
    return texto


class PlexClient:
    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        base_url: str | None = None,
        token: str | None = None,
        circuit: CircuitBreaker | None = None,
    ) -> None:
        settings = get_app_settings()
        if (base_url is None) != (token is None):
            raise ValueError("base_url and token go together")
        base = base_url if base_url is not None else settings.plex_url
        self._base = base.rstrip("/")
        self._section = settings.plex_section_id
        self._client = httpx.AsyncClient(
            timeout=settings.plex_timeout_s,
            headers={
                "Accept": "application/json",
                "X-Plex-Token": token if token is not None else settings.plex_token,
            },
            **outbound_options(transport),
        )
        self._circuit = circuit or get_circuit(CIRCUIT_NAME)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self._client.aclose()

    async def _call(
        self, method: str, path: str, params: dict[str, Any] | None = None
    ) -> httpx.Response:
        if not self._circuit.allow():
            raise PlexUnavailable("Plex is not answering; it will be told later.")
        try:
            response = await self._client.request(
                method, f"{self._base}{path}", params=params
            )
        except httpx.RequestError as error:
            log.warning("%s %s failed: %s", method, path, type(error).__name__)
            self._circuit.record_failure(f"{type(error).__name__} talking to Plex")
            raise PlexUnavailable(
                f"Plex did not answer: {type(error).__name__}"
            ) from error
        if response.status_code >= 400:
            log.warning("%s %s -> %d", method, path, response.status_code)
        if response.status_code in (401, 403):
            raise PlexError("Plex refused the token. Check it in Settings.")
        if response.status_code >= 500:
            self._circuit.record_failure(f"HTTP {response.status_code} from Plex")
            raise PlexUnavailable(f"Plex answered HTTP {response.status_code}.")
        self._circuit.record_success()
        if response.status_code >= 400:
            raise PlexError(f"Plex answered HTTP {response.status_code}.")
        return response

    async def _json(
        self, method: str, path: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        response = await self._call(method, path, params)
        try:
            contenedor = response.json().get("MediaContainer")
        except (ValueError, AttributeError) as error:
            raise PlexError(_NO_ES_PLEX) from error
        if not isinstance(contenedor, dict):
            raise PlexError(_NO_ES_PLEX)
        return contenedor

    async def version(self) -> str | None:
        version = (await self._json("GET", "/identity")).get("version")
        return str(version) if version else None

    async def sections(self) -> list[dict[str, Any]]:
        datos = await self._json("GET", "/library/sections")
        secciones = datos.get("Directory", [])
        if not isinstance(secciones, list):
            raise PlexError(_NO_ES_PLEX)
        return [
            {
                "id": str(seccion.get("key")),
                "title": _texto(seccion.get("title")),
                "type": _texto(seccion.get("type")),
                "folders": [
                    lugar["path"]
                    for lugar in _lista(seccion.get("Location"))
                    if isinstance(lugar, dict) and isinstance(lugar.get("path"), str)
                ],
            }
            for seccion in secciones
            if isinstance(seccion, dict)
        ]

    async def album_of_file(self, plex_path: str) -> str | None:
        datos = await self._json(
            "GET",
            f"/library/sections/{self._section}/all",
            params={"type": 10, "file": plex_path},
        )
        for pista in _lista(datos.get("Metadata")):
            if not isinstance(pista, dict):
                continue
            for medio in _lista(pista.get("Media")):
                if not isinstance(medio, dict):
                    continue
                for parte in _lista(medio.get("Part")):
                    if (
                        isinstance(parte, dict)
                        and parte.get("file") == plex_path
                        and pista.get("parentRatingKey")
                    ):
                        return str(pista["parentRatingKey"])
        return None

    async def refresh_album(self, rating_key: str) -> None:
        await self._call("PUT", f"/library/metadata/{_numero(rating_key)}/refresh")
