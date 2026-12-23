from __future__ import annotations
from ipaddress import ip_address, ip_network
from typing import NamedTuple
from urllib.parse import urlsplit, urlunsplit
from starlette.requests import Request
from app.core.settings_store import get_app_settings

_PROXY_HEADERS = ("x-forwarded-for", "forwarded", "x-real-ip")


class NetworkError(ValueError):
    pass


class Network(NamedTuple):
    written: str
    resolved: str
    addresses: int

    @property
    def wider_than_written(self) -> bool:
        return self.written.partition("/")[0].strip() != self.resolved.partition("/")[0]


_TODO_INTERNET = ("0.0.0.0/0", "::/0")
_PREFIJO_MINIMO_PUBLICO = {4: 16, 6: 32}


def parse_network(value: str) -> Network:
    texto = value.strip()
    if not texto:
        raise NetworkError("Empty network")
    if "/" not in texto:
        texto = f"{texto}/{_implied_prefix(texto)}"
    try:
        red = ip_network(texto, strict=False)
    except ValueError as error:
        raise NetworkError(str(error)) from error
    if str(red) in _TODO_INTERNET:
        raise NetworkError(
            "that is every address there is, not a network of yours. Writing it would let anyone who reaches the port in without a password"
        )
    minimo = _PREFIJO_MINIMO_PUBLICO[red.version]
    if red.is_global and red.prefixlen < minimo:
        raise NetworkError(
            f"that reaches far into the internet, not a network of yours. A public network can be /{minimo} at the widest; a private one can be any size"
        )
    return Network(
        written=value.strip(), resolved=str(red), addresses=red.num_addresses
    )


def _implied_prefix(texto: str) -> int:
    if ":" in texto:
        return 128
    partes = texto.split(".")
    if len(partes) != 4:
        return 32
    ceros = 0
    for parte in reversed(partes):
        if parte != "0":
            break
        ceros += 1
    return 32 - 8 * ceros


def network_list(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        partes: list[object] = list(value.split(","))
    elif isinstance(value, list | tuple):
        partes = list(value)
    else:
        partes = [value]
    return [str(parte).strip() for parte in partes if str(parte).strip()]


def parse_networks(values: tuple[str, ...] | list[str]) -> list[Network]:
    return [parse_network(value) for value in values if value.strip()]


def is_local(
    request: Request, declared: tuple[str, ...] | list[str] | None = None
) -> bool:
    if any((header in request.headers for header in _PROXY_HEADERS)):
        return False
    client = request.client
    if client is None:
        return False
    try:
        address = ip_address(client.host)
    except ValueError:
        return False
    mapped = getattr(address, "ipv4_mapped", None)
    if mapped is not None:
        address = mapped
    if address.is_loopback:
        return True
    if declared is None:
        declared = get_app_settings().local_networks
    if not declared:
        return address.is_private or address.is_link_local
    for value in declared:
        try:
            red = ip_network(parse_network(value).resolved)
        except (NetworkError, ValueError):
            continue
        if address.version == red.version and address in red:
            return True
    return False


def loopback_hint(url: str, service: str) -> str:
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        return ""
    if host == "localhost" or host.endswith(".localhost"):
        es_esta = True
    else:
        try:
            direccion = ip_address(host)
        except ValueError:
            return ""
        es_esta = direccion.is_loopback or direccion.is_unspecified
    if not es_esta:
        return ""
    return f" {host} is this machine: if Lydarr runs in a container, that is Lydarr itself, not {service}. Use {service}'s container name if they share a Docker network, or the IP address of the machine it runs on."


def public_url(url: str) -> str:
    try:
        partes = urlsplit(url)
    except ValueError:
        return "(unreadable address)"
    host = partes.netloc.rpartition("@")[2]
    return urlunsplit((partes.scheme, host, partes.path.rstrip("/"), "", ""))


def host_without_port(raw: str) -> str:
    host = raw.strip().lower()
    if host.startswith("["):
        cierre = host.find("]")
        return host[: cierre + 1] if cierre != -1 else ""
    if host.count(":") == 1:
        return host.split(":", 1)[0]
    return host


def host_is_trusted(request: Request) -> bool:
    declared = get_app_settings().trusted_hosts
    if not declared:
        return True
    host = host_without_port(request.headers.get("host", ""))
    if not host:
        return False
    if host in {"localhost", "127.0.0.1", "::1", "[::1]"}:
        return True
    try:
        ip_address(host.strip("[]"))
    except ValueError:
        pass
    else:
        return True
    return any(
        (_coincide(host, name.strip().lower()) for name in declared if name.strip())
    )


def _coincide(host: str, declarado: str) -> bool:
    if declarado.startswith("*."):
        return host.endswith(declarado[1:])
    return host == declarado


__all__ = [
    "Network",
    "NetworkError",
    "host_is_trusted",
    "host_without_port",
    "is_local",
    "parse_network",
    "parse_networks",
    "public_url",
]
