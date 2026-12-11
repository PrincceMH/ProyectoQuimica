"""Papers que quedan en cada etapa del filtro, por planta y enfermedad (consulta en vivo, sin caché)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config
from fuentes import http, taxonomia
from servicios import catalogo, criterios

# --sin-cuartil muestra el efecto de los demás filtros ignorando el cuartil
claves = [a for a in sys.argv[1:] if not a.startswith("--")] or ["diabetes", "gastritis", "resfrios"]
cuartiles = ("Q1", "Q2", "Q3", "Q4", "Sin cuartil") if "--sin-cuartil" in sys.argv else config.CUARTILES_ENFERMEDAD
for clave in claves:
    enf = catalogo.enfermedad(clave)
    print(f"\n== {enf['nombre']} (cuartiles {cuartiles[0]}-{cuartiles[-1]})")
    print(f"{'planta':28}{'nombre':>8}{'+tema':>8}{'+inglés':>9}{'+años':>7}{'+cuartil':>10}")
    for _, fila in catalogo.plantas_por_enfermedad(clave).iterrows():
        n = fila["nombre_cientifico"]
        try:
            try:
                cg = taxonomia.buscar_taxon(n)["clave_gbif"]
            except http.ErrorFuente:
                cg = None
            r = criterios.buscar_evidencia(n, catalogo.terminos_alternativos(n, cg), enf["consulta_pubmed"],
                                           enf.get("terminos_libres", ""), config.ANIOS_DEFECTO, cuartiles, 3, 40)
            e = [x[1] for x in r["criterios"]["etapas"]]
            print(f"{n:28}{e[0]:>8}{e[1]:>8}{e[2]:>9}{e[3]:>7}{e[4]:>10}")
        except http.ErrorFuente as err:
            print(f"{n:28} ERROR: {err}")
