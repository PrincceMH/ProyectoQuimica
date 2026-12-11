"""Genera y guarda en cache/ las fichas, análisis por enfermedad y fotos del catálogo."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")

import config
from servicios import cache

PLANTAS = ["Minthostachys mollis",
           "Uncaria tomentosa",
           "Smallanthus sonchifolius",
           "Lepidium meyenii",
           "Croton lechleri",
           "Gentianella alborosea"]
ENFERMEDADES = ["resfrios", "diabetes", "higado", "faringitis", "gastritis"]

forzar = "--forzar" in sys.argv
problemas = []

for nombre in PLANTAS:
    t = time.time()
    f, del_cache = cache.obtener_ficha(nombre, n_papers=8, anios_recientes=config.ANIOS_DEFECTO, forzar=forzar)
    estado = "caché" if del_cache else f"generada ({f.get('ia_modelo_real') or 'sin IA'})"
    print(f"[ficha] {nombre:28s} {estado:32s} {time.time() - t:5.1f} s · "
          f"{f['kpi']['papers']} papers · errores: {f['errores'] or 'ninguno'}")
    if f["errores"]:
        problemas.append(f"{nombre}: {f['errores']}")

for clave in ENFERMEDADES:
    t = time.time()
    r, del_cache = cache.obtener_enfermedad(clave, forzar=forzar)
    estado = "caché" if del_cache else "generada"
    print(f"[enfermedad] {clave:22s} {estado:32s} {time.time() - t:5.1f} s · "
          f"{len(r['ranking'])} plantas · errores: {r['errores'] or 'ninguno'}")
    if r["errores"]:
        problemas.append(f"{clave}: {r['errores']}")

# Fotos de las tarjetas del catálogo (cache/fotos_catalogo.json)
t = time.time()
fotos = cache.fotos_catalogo()
sin_foto = [n for n, foto in fotos.items() if not foto]
print(f"[catálogo] fotos {len(fotos) - len(sin_foto)} de {len(fotos)} plantas{'':16s} {time.time() - t:5.1f} s")
if sin_foto:
    problemas.append(f"sin foto en el catálogo: {', '.join(sin_foto)}")

print("\nListo." if not problemas else "\nTerminado con avisos (revisar):\n  - " + "\n  - ".join(problemas))
