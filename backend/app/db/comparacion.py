from __future__ import annotations
from typing import Any
from sqlalchemy import CheckConstraint, Enum, MetaData, String


def checks_de_enumerados(metadata: MetaData) -> set[str]:
    return {
        str(restriccion.name)
        for tabla in metadata.tables.values()
        for restriccion in tabla.constraints
        if isinstance(restriccion, CheckConstraint)
        and getattr(restriccion, "_type_bound", False)
        and (restriccion.name is not None)
    }


def comparar_tipo(
    _context: Any,
    _columna_base: Any,
    _columna_modelo: Any,
    tipo_base: Any,
    tipo_modelo: Any,
) -> bool | None:
    if isinstance(tipo_modelo, Enum) and isinstance(tipo_base, String):
        return False
    return None


def es_check_de_enumerado(diferencia: tuple[Any, ...], nombres: set[str]) -> bool:
    accion, objeto = (diferencia[0], diferencia[1])
    return (
        accion == "remove_constraint"
        and isinstance(objeto, CheckConstraint)
        and (str(objeto.name) in nombres)
    )
