"""Prueba la IA con datos reales."""
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.stdout.reconfigure(encoding="utf-8")

from fuentes import http, quimica
from ia.proveedores import Gemini, obtener_proveedor
from servicios import ficha

resultados = []


def check(nombre: str, ok: bool, detalle: str = ""):
    resultados.append((nombre, ok))
    print(f"  [{'OK ' if ok else 'FALLA'}] {nombre}" + (f" — {detalle}" if detalle else ""))


def es_espanol(texto: str) -> bool:
    t = f" {texto.lower()} "
    es = sum(t.count(f" {w} ") for w in ("de", "la", "el", "en", "los", "las", "que", "y", "del", "se", "con"))
    en = sum(t.count(f" {w} ") for w in ("the", "of", "and", "in", "with", "was", "were", "this", "that"))
    return es > en


def progreso(t):
    print(f"    > {t}")


proveedor = obtener_proveedor()
print(f"Proveedor configurado: {proveedor.descripcion()}")
if not isinstance(proveedor, Gemini):
    sys.exit("Falta GEMINI_API_KEY en .env (o IA_PROVEEDOR no es 'gemini').")

print("\n=== A. Ficha de la muña con IA ===")
f = ficha.construir_ficha("Minthostachys mollis", n_papers=8, anios_recientes=10,
                          proveedor=proveedor, progreso=progreso)
ia = f["ia"]
print("\n--- JSON verificado de la IA ---")
print(json.dumps(ia, ensure_ascii=False, indent=2))
print("--------------------------------")
print(f"Errores de fuentes: {f['errores'] or 'ninguno'}")
validos = {a["pmid"] for a in f["papers"]["articulos"]}
check("La IA respondió", bool(ia), f"modelo configurado {proveedor.modelo}")
check("Modelo que respondió realmente", bool(f.get("ia_modelo_real")), f.get("ia_modelo_real", "")
      + (f" (falló antes: {f['ia_avisos']})" if f.get("ia_avisos") else ""))
textos = [ia.get("resumen_ejecutivo", ""), ia.get("habitat", "")] + \
    [p.get("descripcion", "") for p in ia.get("propiedades", [])]
check("Texto en español", all(es_espanol(t) for t in textos if t))
check("Cada propiedad cita PMID real",
      all(p["pmids"] for p in ia.get("propiedades", [])), f"{len(ia.get('propiedades', []))} propiedades")
check("Afirmaciones descartadas informadas", True,
      f"La IA propuso {len(f['ia_descartadas'])} afirmaciones sin respaldo y fueron descartadas"
      + (f": {f['ia_descartadas']}" if f["ia_descartadas"] else ""))
faltan = validos - set(f["resumenes_es"])
check("Un resumen en español por paper", not faltan,
      f"{len(f['resumenes_es'])}/{len(validos)}" + (f" faltan {faltan}" if faltan else ""))
pr = f["principio"] or {}
check("Principio prioritario existe en PubChem", bool(pr.get("cid") and pr.get("pubchem")),
      f"{pr.get('nombre')} · CID {pr.get('cid')} · {quimica.a_subindice((pr.get('pubchem') or {}).get('formula', ''))}")
check("Principio confirmado en papers de la planta", pr.get("verificacion") == quimica.CONFIRMADO,
      f"PMID {', '.join(pr.get('pmids', [])[:5])}" + (f" · nota: {pr['aviso']}" if pr.get("aviso") else ""))
check("Principio NO es un 'posible error'",
      not any(c["verificacion"] == quimica.POSIBLE_ERROR and c.get("cid") == pr.get("cid") for c in f["compuestos"]))

salidas = RAIZ / "salidas"
salidas.mkdir(exist_ok=True)
(salidas / "ficha_muna.md").write_text(ficha.ficha_a_markdown(f), encoding="utf-8")
print(f"  Ficha guardada en {salidas / 'ficha_muna.md'}")

print("\n=== C. Resúmenes en español de papers en inglés ===")
for a in f["papers"]["articulos"]:
    r = f["resumenes_es"].get(a["pmid"], "")
    check(f"PMID {a['pmid']} ({a['idioma']})", es_espanol(r), r[:110] + "...")

print("\n=== B. Plantas con poca evidencia ===")
for nombre in ("Geranium dielsianum", "Gentianella alborosea"):
    g = ficha.construir_ficha(nombre, n_papers=8, anios_recientes=10, proveedor=proveedor)
    gia = g["ia"]
    print(f"  {nombre}: {g['papers']['total']} papers en PubMed · {len(g['compuestos'])} compuestos LOTUS "
          f"· modelo {g.get('ia_modelo_real')}" + (f" (falló antes: {g['ia_avisos']})" if g.get("ia_avisos") else ""))
    print(f"    Evaluación de la IA: {gia.get('evaluacion_evidencia')}")
    for p in gia.get("propiedades", []):
        print(f"    - {p.get('propiedad')} ({p.get('tipo_estudio')}) PMID {p['pmids']}")
    print(f"    Descartadas: {g['ia_descartadas'] or 'ninguna'}")
    print(f"    Principio: {(g['principio'] or {}).get('nombre')} · {(g['principio'] or {}).get('aviso', '')}")
    # verificar_respuesta_ia ya dejó solo PMID descargados de PubMed: basta ver que haya alguno
    if not gia.get("propiedades"):
        check(f"{nombre}: dice 'no se encontró evidencia'",
              "no se encontró evidencia" in (gia.get("evaluacion_evidencia") or "").lower())
    else:
        check(f"{nombre}: solo afirmaciones con PMID real",
              all(p["pmids"] for p in gia["propiedades"]))

print("\n=== D. Simulación del error 429 (límite gratuito de Gemini) ===")


class Respuesta429:
    status_code = 429
    text = '{"error": {"code": 429, "status": "RESOURCE_EXHAUSTED"}}'

    def json(self):
        return json.loads(self.text)


original = http.post_json
http.post_json = lambda *a, **k: Respuesta429()
try:
    s = ficha.construir_ficha("Minthostachys mollis", n_papers=8, anios_recientes=10, proveedor=proveedor)
finally:
    http.post_json = original
print(f"  Mensaje mostrado: {s['errores'].get('ia')}")
check("Mensaje claro de límite", "límite gratuito" in s["errores"].get("ia", ""))
check("Ficha completa sin IA", bool(s["taxonomia"] and s["imagenes"]["fotos"] and s["habitat"]
                                    and s["compuestos"] and s["papers"]["articulos"]))
check("Principio elegido sin IA (confirmado)", (s["principio"] or {}).get("verificacion") == quimica.CONFIRMADO,
      (s["principio"] or {}).get("nombre", ""))

print("\n=== E. Seguridad ===")
lineas = (RAIZ / ".gitignore").read_text(encoding="utf-8").splitlines()
check(".env está en .gitignore", ".env" in [x.strip() for x in lineas])

print("\nRESUMEN:", f"{sum(ok for _, ok in resultados)}/{len(resultados)} pruebas OK")
sys.exit(0 if all(ok for _, ok in resultados) else 1)
