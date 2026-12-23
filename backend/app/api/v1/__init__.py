from fastapi import APIRouter, Depends
from app.api.deps import require_api_key
from app.api.v1 import (
    acciones,
    alias_artista,
    biblioteca,
    busqueda,
    carpetas,
    carpetas_vacias,
    cobertura,
    cobertura_biblioteca,
    cobertura_calidad,
    cobertura_letras,
    coleccion,
    conexion,
    descartes,
    letra_incrustada,
    letras,
    novedades,
    plex,
    primera_partida,
    registro,
    reproduccion,
    respaldos,
    sistema,
)

router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_api_key)])
router.include_router(acciones.router)
router.include_router(alias_artista.router)
router.include_router(plex.router)
router.include_router(primera_partida.router)
router.include_router(biblioteca.router)
router.include_router(carpetas_vacias.router)
router.include_router(descartes.router)
router.include_router(busqueda.router)
router.include_router(carpetas.router)
router.include_router(cobertura.router)
router.include_router(cobertura_biblioteca.router)
router.include_router(cobertura_calidad.router)
router.include_router(cobertura_letras.router)
router.include_router(coleccion.router)
router.include_router(conexion.router)
router.include_router(letras.router)
router.include_router(letra_incrustada.router)
router.include_router(novedades.router)
router.include_router(registro.router)
router.include_router(reproduccion.router)
router.include_router(respaldos.router)
router.include_router(sistema.router)
__all__ = ["router"]
