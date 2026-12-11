"""Prueba cada conector bibliográfico: OK, Sin clave o el error devuelto."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fuentes import bases, http, pubmed, sjr


def probar(nombre, funcion):
    try:
        n = funcion()
        print(f"{nombre:16} OK ({n} resultados)")
    except http.ErrorFuente as e:
        print(f"{nombre:16} ERROR: {e}")


estado = bases.estado()
probar("PubMed", lambda: pubmed.buscar_candidatos('"Minthostachys mollis"[tiab] AND english[Language]', 2019, 5)[0])
for base, funcion in ((bases.SCIENCEDIRECT, bases.buscar_sciencedirect), (bases.WOS, bases.buscar_wos)):
    if estado[base] == "Sin clave":
        print(f"{base:16} Sin clave")
    else:
        probar(base, lambda f=funcion: len(f('"Minthostachys mollis"', 2019, 2026, 5)))
print(f"{'SJR (cuartiles)':16} {'OK' if sjr.disponible() else 'Sin data/sjr.csv (python scripts/descargar_sjr.py)'}")
