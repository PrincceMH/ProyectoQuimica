"""Prueba cada conector bibliográfico autorizado (uso: python scripts/probar_bases.py).

Por base imprime: OK / Sin clave / Error (autenticación, conexión o acceso, con motivo) / Límite alcanzado.
Nunca imprime las claves.
"""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fuentes import bases, consultas, http, pubmed, sjr

NOMBRE, SINONIMOS = "Minthostachys mollis", []
HOY = dt.date.today().year
DESDE = HOY - 7


def probar(base: str, funcion) -> None:
    if not bases.tiene_clave(base):
        print(f"{base:16} Sin clave")
        return
    try:
        n = funcion()
        print(f"{base:16} OK ({n} resultados)")
    except http.ErrorFuente as e:
        if getattr(e, "codigo", None) == 429:
            print(f"{base:16} Límite alcanzado ({bases.motivo(e) if str(e) != bases.LIMITE else 'tope diario local'})")
        else:
            print(f"{base:16} Error: {bases.motivo(e)}")


def _pubmed() -> int:
    q = consultas.consulta_seccion(NOMBRE, SINONIMOS, "composicion", bases.PUBMED)
    return pubmed.contar_desde(q, DESDE)


def _sciencedirect() -> int:
    q = consultas.consulta_seccion(NOMBRE, SINONIMOS, "composicion", bases.SCIENCEDIRECT)
    return len(bases.buscar_sciencedirect(q, DESDE, HOY, 5))


def _wos() -> int:
    q = consultas.consulta_seccion(NOMBRE, SINONIMOS, "composicion", bases.WOS)
    return len(bases.buscar_wos(q, DESDE, HOY, 5))


if __name__ == "__main__":
    print(f"Consulta de prueba: «{NOMBRE}» + composición química ({DESDE}-{HOY})\n")
    probar(bases.PUBMED, _pubmed)
    probar(bases.SCIENCEDIRECT, _sciencedirect)
    probar(bases.WOS, _wos)
    if bases.tiene_clave(bases.WOS):
        print(f"{'':16} WoS: {bases.consultas_hoy(bases.WOS)} de {bases.limite_wos()} consultas hoy (WOS_DAILY_LIMIT)")
    if sjr.disponible():
        print(f"{'SJR (cuartiles)':16} OK (edición {sjr.anio_lista() or 'año desconocido'})")
    else:
        print(f"{'SJR (cuartiles)':16} AVISO: falta data/sjr.csv; sin ella ningún artículo tiene cuartil verificado "
              "y los filtros por cuartil lo excluyen todo. Ejecuta: python scripts/descargar_sjr.py")
