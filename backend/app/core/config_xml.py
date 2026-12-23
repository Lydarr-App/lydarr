from __future__ import annotations
import os
import pyexpat
import threading
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from app.core.red import network_list
from app.core.settings_store import HOST_FIELDS, parse_setting, setting_problem
from app.services import presencia

FILE_NAME = "config.xml"
ELEMENTS: dict[str, str] = {
    "Port": "port",
    "BindAddress": "bind_address",
    "UrlBase": "url_base",
    "ApiKey": "api_key",
    "InstanceName": "instance_name",
    "LogLevel": "log_level",
    "AuthenticationRequired": "auth_method",
    "TrustedNetworks": "local_networks",
    "AllowedHosts": "trusted_hosts",
}
assert set(ELEMENTS.values()) == HOST_FIELDS
NEW_INSTALL_HOSTS: tuple[str, ...] = ("lydarr",)
ACCESS_ELEMENTS = frozenset(
    {
        "AuthenticationRequired",
        "AuthenticationMethod",
        "TrustedNetworks",
        "AllowedHosts",
    }
)
_AUTH_REQUIRED = {"DisabledForLocalAddresses": "except_local", "Enabled": "always"}
_AUTH_METHOD = "Forms"
MAX_BYTES = 64 * 1024
MAX_DEPTH = 32
_ESCRITOR = threading.Lock()


class ConfigXmlError(Exception):
    pass


@dataclass(frozen=True)
class HostConfig:
    values: dict[str, Any] = field(default_factory=dict)
    problems: tuple[str, ...] = ()
    problem_by_setting: dict[str, str] = field(default_factory=dict)
    closed: bool = False
    unreadable: bool = False


def _sin_dtd(texto: bytes) -> ET.Element:

    def con_doctype(*_: object) -> None:
        raise ConfigXmlError("config.xml cannot declare a DOCTYPE.")

    nivel = 0

    def abre(*_: object) -> None:
        nonlocal nivel
        nivel += 1
        if nivel > MAX_DEPTH:
            raise ConfigXmlError(
                f"config.xml nests elements more than {MAX_DEPTH} levels deep."
            )

    def cierra(*_: object) -> None:
        nonlocal nivel
        nivel -= 1

    explorador = pyexpat.ParserCreate()
    explorador.StartDoctypeDeclHandler = con_doctype
    explorador.StartElementHandler = abre
    explorador.EndElementHandler = cierra
    try:
        explorador.Parse(texto, True)
        analizador = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
        analizador.feed(texto)
        return analizador.close()
    except (pyexpat.ExpatError, ET.ParseError) as error:
        raise ConfigXmlError(f"config.xml is not valid XML: {error}") from error


def _lee_raiz(path: Path) -> ET.Element:
    try:
        with path.open("rb") as archivo:
            texto = archivo.read(MAX_BYTES + 1)
    except OSError as error:
        raise ConfigXmlError(f"config.xml cannot be read: {error.strerror}") from error
    if len(texto) > MAX_BYTES:
        raise ConfigXmlError(f"config.xml is larger than {MAX_BYTES // 1024} KB.")
    raiz = _sin_dtd(texto)
    if raiz.tag != "Config":
        raise ConfigXmlError("config.xml has to start with <Config>.")
    return raiz


def _valor(elemento: str, texto: str) -> tuple[Any, str | None]:
    ajuste = ELEMENTS[elemento]
    crudo: Any = texto.strip()
    if elemento == "AuthenticationRequired":
        if crudo not in _AUTH_REQUIRED:
            opciones = " or ".join(_AUTH_REQUIRED)
            return (None, f"{elemento} has to be {opciones}.")
        crudo = _AUTH_REQUIRED[crudo]
    elif elemento == "TrustedNetworks":
        crudo = network_list(crudo)
    valor, problema = parse_setting(ajuste, crudo)
    return (valor, None if problema is None else f"{elemento}: {problema}")


def read_config_xml(path: Path) -> HostConfig | None:
    if presencia.presence(path) is presencia.Presence.ABSENT:
        return None
    try:
        raiz = _lee_raiz(path)
    except ConfigXmlError as error:
        return HostConfig(problems=(str(error),), closed=True, unreadable=True)
    valores: dict[str, Any] = {}
    problemas: list[str] = []
    por_ajuste: dict[str, str] = {}
    cerrado = False
    for elemento in (*ELEMENTS, "AuthenticationMethod"):
        encontrados = raiz.findall(elemento)
        if not encontrados:
            continue
        problema: str | None
        if len(encontrados) > 1:
            problema = f"{elemento} appears more than once."
        elif elemento == "AuthenticationMethod":
            texto = (encontrados[0].text or "").strip()
            problema = None if texto == _AUTH_METHOD else f"{elemento} has to be Forms."
        else:
            valor, problema = _valor(elemento, encontrados[0].text or "")
            if problema is None:
                valores[ELEMENTS[elemento]] = valor
        if problema is not None:
            problemas.append(problema)
            if elemento in ELEMENTS:
                por_ajuste[ELEMENTS[elemento]] = problema
            cerrado = cerrado or elemento in ACCESS_ELEMENTS
    if cerrado:
        valores["auth_method"] = "always"
    return HostConfig(
        values=valores,
        problems=tuple(problemas),
        problem_by_setting=por_ajuste,
        closed=cerrado,
    )


def _texto(ajuste: str, valor: Any) -> str:
    if ajuste == "auth_method":
        return next((k for k, v in _AUTH_REQUIRED.items() if v == valor))
    if isinstance(valor, list | tuple):
        return ",".join((str(parte) for parte in valor))
    return str(valor)


def write_config_xml(path: Path, changes: Mapping[str, Any]) -> None:
    por_elemento = {e: a for e, a in ELEMENTS.items() if a in changes}
    desconocidos = set(changes) - set(ELEMENTS.values())
    if desconocidos:
        raise ConfigXmlError(f"Not part of config.xml: {sorted(desconocidos)}")
    for ajuste, valor in changes.items():
        problema = setting_problem(ajuste, valor)
        if problema is not None:
            raise ConfigXmlError(problema)
    with _ESCRITOR:
        existe = presencia.exists(path)
        raiz = _lee_raiz(path) if existe else ET.Element("Config")
        for elemento, ajuste in por_elemento.items():
            nodos = raiz.findall(elemento)
            for sobrante in nodos[1:]:
                raiz.remove(sobrante)
            nodo = nodos[0] if nodos else ET.SubElement(raiz, elemento)
            nodo.text = _texto(ajuste, changes[ajuste])
        if raiz.find("AuthenticationMethod") is None:
            ET.SubElement(raiz, "AuthenticationMethod").text = _AUTH_METHOD
        ET.indent(raiz, space="  ")
        contenido = ET.tostring(raiz, encoding="utf-8") + b"\n"
        modo = path.stat().st_mode & 4095 if existe else 384
        temporal = path.with_name(f".{path.name}.tmp")
        temporal.unlink(missing_ok=True)
        descriptor = os.open(temporal, os.O_WRONLY | os.O_CREAT | os.O_EXCL, modo)
        try:
            with os.fdopen(descriptor, "wb") as archivo:
                os.fchmod(archivo.fileno(), modo)
                archivo.write(contenido)
                archivo.flush()
                os.fsync(archivo.fileno())
            os.replace(temporal, path)
        except BaseException:
            temporal.unlink(missing_ok=True)
            raise
        carpeta = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(carpeta)
        finally:
            os.close(carpeta)
