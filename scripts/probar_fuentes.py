"""Prueba los conectores contra las APIs reales."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")

from fuentes import http, imagenes, pubmed, quimica, taxonomia

PLANTAS = ["Minthostachys mollis", "Uncaria tomentosa", "Smallanthus sonchifolius"]
fallos = []


def probar(planta: str, etiqueta: str, funcion):
    try:
        funcion()
    except Exception as e:
        fallos.append(f"{planta} · {etiqueta}: {type(e).__name__}: {e}")
        print(f"   ERROR en {etiqueta}: {e}")


for nombre in PLANTAS:
    print("=" * 78)
    print(nombre.upper())
    datos = {}

    def tax():
        t = taxonomia.buscar_taxon(nombre)
        datos["t"] = t
        print(f"[GBIF] {t['nombre_con_autor']} | {t['estado']} | {t['tipo_coincidencia']} {t['confianza']}%")
        print(f"       {t['reino']} > {t['filo']} > {t['clase']} > {t['orden']} > {t['familia']} > "
              f"{t['genero']} > {t['especie']}  (clave {t['clave_gbif']})")
        nc = taxonomia.nombres_comunes(t["clave_gbif"])
        print(f"       Nombres comunes: " + " | ".join(f"{k}: {', '.join(v[:5])}" for k, v in nc.items()))
    probar(nombre, "taxonomía", tax)
    clave = datos.get("t", {}).get("clave_gbif")

    def fotos():
        f = imagenes.obtener_fotos(nombre, clave)
        print(f"[iNat] {len(f['fotos'])} fotos · {f.get('url_taxon')}")
        if f["fotos"]:
            print(f"       {f['fotos'][0]['url']} · {f['fotos'][0]['licencia']}")
        assert f["fotos"], "sin fotos"
    probar(nombre, "imágenes", fotos)

    def habitat():
        h = taxonomia.ocurrencias_peru(clave)
        print(f"[GBIF] Registros Perú: {h['total_peru']} (mundo {h['total_mundo']}) · puntos mapa: {len(h['puntos'])}")
        print(f"       Departamentos: {h['departamentos']}")
        print(f"       Altitud: {h['altitud']}")
        print(f"       Países: {[(p['pais'], p['registros']) for p in h['paises'][:5]]}")
        assert h["total_peru"] > 0
    probar(nombre, "hábitat", habitat)

    def quim():
        comp = quimica.compuestos_planta(clave, nombre)
        familias = {}
        for c in comp:
            familias[c["familia"]] = familias.get(c["familia"], 0) + 1
        print(f"[Wikidata/LOTUS] {len(comp)} compuestos · familias: {familias}")
        con_cid = next(c for c in comp if c["cid"])
        p = quimica.propiedades(con_cid["cid"])
        print(f"[PubChem] {con_cid['nombre']} → CID {p['cid']} · {quimica.a_subindice(p['formula'])} · "
              f"PM {p['peso_molecular']} · XLogP {p['xlogp']} · TPSA {p['tpsa']} · "
              f"Lipinski {'cumple' if p['lipinski']['cumple'] else 'no cumple'}")
        print(f"          SMILES {p['smiles']}")
        sdf = quimica.sdf_3d(p["cid"])
        print(f"          SDF 3D: {'sí' if sdf else 'no disponible'} · imagen {p['imagen_2d']}")
        assert comp and p["smiles"]
    probar(nombre, "química", quim)

    def papers():
        res = pubmed.buscar_papers(pubmed.consulta_planta(nombre), maximo=3, anios_recientes=10)
        print(f"[PubMed] Total: {res['total']}")
        for a in res["articulos"]:
            print(f"   PMID {a['pmid']} ({a['anio']}, {a['idioma']}) [{a['nivel_evidencia']} · {a['tipo_estudio']}]")
            print(f"     {a['titulo'][:110]}")
            print(f"     {a['url_pubmed']}" + (f" · {a['url_pmc']}" if a['url_pmc'] else ""))
        assert len(res["articulos"]) == 3
    probar(nombre, "PubMed", papers)

print("=" * 78)
print("Búsqueda por nombre común 'muña' en GBIF:",
      [c["nombre_cientifico"] for c in taxonomia.buscar_por_nombre_comun("muña")][:5])
print("Departamento normalizado: 'Departamento de Junin' ->", taxonomia.normalizar_departamento("Departamento de Junin"))
print()
print("RESULTADO:", "TODAS LAS FUENTES OK" if not fallos else f"{len(fallos)} FALLOS")
for f in fallos:
    print("  -", f)
sys.exit(1 if fallos else 0)
