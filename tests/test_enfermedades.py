"""Página de enfermedades (servicio): ranking, IA verificada, informes. Todo simulado."""
import pytest

from fuentes import http, pubmed, taxonomia
from ia.proveedores import ErrorIA, ProveedorBase
from servicios import catalogo, criterios, enfermedades, informe_pdf


def articulo(pmid, nivel, anio=2023, cuartil="Q1", resumen="Resumen del estudio."):
    return {"pmid": pmid, "titulo": f"Estudio {pmid}", "autores": ["Lopez A"], "revista": "Revista",
            "revista_abrev": "Rev", "anio": anio, "tipo_estudio": "Estudio en animales", "nivel_evidencia": nivel,
            "resumen": resumen, "volumen": "", "numero": "", "paginas": "", "doi": "", "cuartil": cuartil}


def CRITERIOS(n):
    return {"bases": ["PubMed"], "estado_bases": {}, "consulta": "q", "anio_desde": 2019, "anio_hasta": 2026,
            "cuartiles": ["Q1", "Q2"], "encontrados": n, "revisados": n, "cumplen": n,
            "etapas": [["Coinciden con el nombre de la planta", n], ["Revista Q1-Q2", n]], "errores": {},
            "sjr_disponible": True}


# Papers simulados por planta: la maca tiene mejor evidencia que el yacón
PAPERS = {"Smallanthus sonchifolius": [articulo("1001", "Baja")],
          "Moringa oleifera": [articulo("1002", "Alta"), articulo("1003", "Media")]}


class IAFalsa(ProveedorBase):
    nombre, modelo, disponible = "Falsa", "modelo-falso", True

    def __init__(self, respuesta=None, error=None):
        self.respuesta, self.error = respuesta, error

    def generar_json(self, instrucciones, contenido):
        if self.error:
            raise ErrorIA(self.error)
        return self.respuesta


@pytest.fixture
def sin_apis(monkeypatch):
    monkeypatch.setattr(taxonomia, "buscar_taxon", lambda n: {"clave_gbif": None})
    monkeypatch.setattr(catalogo, "terminos_alternativos", lambda n, c: [])

    def evidencia(nombre, alternativos, tema, libre, anios, cuartiles, maximo, candidatos=100):
        arts = PAPERS.get(nombre, [])
        return {"total": len(arts) * 10, "articulos": arts, "url_busqueda": "u",
                "criterios": CRITERIOS(len(arts) * 10)}

    def general(consulta, anios, cuartiles, maximo, candidatos=60):
        return {"total": 1, "articulos": [articulo("2001", "Media")], "criterios": CRITERIOS(1)}
    monkeypatch.setattr(criterios, "buscar_evidencia", evidencia)
    monkeypatch.setattr(criterios, "buscar_general", general)


RESPUESTA = {
    "resumen": "Resumen sobre *Moringa oleifera*.",
    "ranking": [{"planta": "Smallanthus sonchifolius", "justificacion": "j1", "pmids": ["1001"]},
                {"planta": "Moringa oleifera", "justificacion": "j2", "pmids": ["1002", "7777777"]},
                {"planta": "Planta inventada", "justificacion": "j3", "pmids": ["8888888"]}],
    "plan_accion": [{"paso": 1, "accion": "Evaluación médica.", "pmids": []},
                    {"paso": 2, "accion": "Dieta.", "pmids": ["1002"]}],
    "precauciones": [{"texto": "Consultar al médico.", "pmids": ["1003"]}],
}


def test_ranking_ordenado_por_evidencia(sin_apis):
    r = enfermedades.analizar_enfermedad("diabetes", proveedor=IAFalsa(RESPUESTA))
    nombres = [p["nombre_cientifico"] for p in r["ranking"]]
    assert nombres[0] == "Moringa oleifera" and nombres.index("Smallanthus sonchifolius") > 0
    assert r["ranking"][0]["mejor_nivel"] == "Alta" and r["ranking"][0]["papers"] == 20
    assert r["enfermedad"]["codigo"] == "13.23"
    # las plantas sin papers van al final
    sin = [p for p in r["ranking"] if not p["papers"]]
    assert r["ranking"][-len(sin):] == sin


def test_la_ia_no_inventa(sin_apis):
    r = enfermedades.analizar_enfermedad("diabetes", proveedor=IAFalsa(RESPUESTA))
    plantas_ia = [x["planta"] for x in r["ia"]["ranking"]]
    assert "Planta inventada" not in plantas_ia
    assert r["ia"]["ranking"][1]["pmids"] == ["1002"]  # el PMID 7777777 se quitó
    assert len(r["ia_descartadas"]) == 1 and "8888888" in r["ia_descartadas"][0]["motivo"]


def test_justificaciones_siguen_el_orden_de_la_tabla(sin_apis):
    r = enfermedades.analizar_enfermedad("diabetes", proveedor=IAFalsa(RESPUESTA))
    pos = [i for i, _ in enfermedades.justificaciones(r)]
    assert pos == sorted(pos)
    por_planta = {x["planta"]: i for i, x in enfermedades.justificaciones(r)}
    assert por_planta["Moringa oleifera"] < por_planta["Smallanthus sonchifolius"]


def test_si_la_ia_falla_el_ranking_sigue(sin_apis):
    r = enfermedades.analizar_enfermedad("diabetes", proveedor=IAFalsa(error="HTTP 503"))
    assert r["ia"] == {} and "ia" in r["errores"] and r["ia_modelo_real"] == ""
    assert r["ranking"][0]["papers"] > 0


def test_error_de_pubmed_en_una_planta_no_rompe_todo(sin_apis, monkeypatch):
    def evidencia(nombre, *a, **k):
        if nombre == "Moringa oleifera":
            raise http.ErrorFuente("caído")
        return {"total": 0, "articulos": [], "url_busqueda": "", "criterios": CRITERIOS(0)}
    monkeypatch.setattr(criterios, "buscar_evidencia", evidencia)
    r = enfermedades.analizar_enfermedad("diabetes", proveedor=IAFalsa(RESPUESTA))
    assert "Moringa oleifera" in r["errores"]
    assert r["incompleto"]  # un resultado incompleto no se guarda en la caché


def test_resultado_incompleto_no_se_guarda(monkeypatch, tmp_path, sin_apis):
    from servicios import cache
    monkeypatch.setattr(cache, "CARPETA", tmp_path)

    def evidencia(nombre, *a, **k):
        raise http.ErrorFuente("HTTP 429")
    monkeypatch.setattr(criterios, "buscar_evidencia", evidencia)
    monkeypatch.setattr(enfermedades, "obtener_proveedor", lambda: IAFalsa({}))
    r, de_cache = cache.obtener_enfermedad("diabetes")
    assert not de_cache and not r["en_cache"] and not list(tmp_path.rglob("*.json"))


@pytest.mark.parametrize("clave", ["resfrios", "gripe", "diabetes", "gastritis", "hipertension", "colesterol",
                                   "faringitis", "ansiedad", "infeccion_urinaria", "acne", "higado"])
def test_enfermedades_comunes_devuelven_plantas_con_papers(clave, sin_apis, monkeypatch):
    # Regresión: una enfermedad común no puede quedar sin ninguna planta con papers
    def evidencia(nombre, *a, **k):
        return {"total": 4, "articulos": [articulo("3001", "Media")], "url_busqueda": "u",
                "criterios": CRITERIOS(4)}
    monkeypatch.setattr(criterios, "buscar_evidencia", evidencia)
    r = enfermedades.analizar_enfermedad(clave, proveedor=IAFalsa({}))
    assert r["ranking"], f"{clave} no tiene plantas asociadas en el catálogo"
    assert any(p["papers"] for p in r["ranking"])


def test_tema_sin_plantas_en_el_catalogo(sin_apis):
    r = enfermedades.analizar_enfermedad("acidosis", proveedor=IAFalsa(RESPUESTA))
    assert r["ranking"] == [] and r["otras"]["articulos"]


def test_tema_inexistente():
    with pytest.raises(ValueError):
        enfermedades.analizar_enfermedad("no_existe", proveedor=IAFalsa({}))


def test_plan_de_accion_empieza_con_evaluacion_medica(enfermedad_faringitis):
    primero = enfermedad_faringitis["ia"]["plan_accion"][0]
    assert primero["paso"] == 1 and "médic" in primero["accion"].lower()


def test_markdown_del_informe(enfermedad_faringitis):
    md = enfermedades.informe_a_markdown(enfermedad_faringitis)
    assert md.startswith("# ") and "Plan de acción educativo" in md and "Referencias (Vancouver)" in md
    assert "Información educativa. No reemplaza la consulta médica." in md


def test_pdf_de_la_enfermedad(enfermedad_faringitis):
    datos = informe_pdf.generar_pdf_enfermedad(enfermedad_faringitis)
    assert datos[:5] == b"%PDF-" and len(datos) > 5000


def test_pdf_de_tema_sin_plantas(sin_apis):
    r = enfermedades.analizar_enfermedad("acidosis", proveedor=IAFalsa({}))
    assert informe_pdf.generar_pdf_enfermedad(r)[:5] == b"%PDF-"


# --- Criterios estrictos y evidencia verificada por planta ---
TEXTO_MORINGA = ("Moringa oleifera leaf extract reduced fasting blood glucose in diabetic rats. "
                 "The hypoglycemic effect was associated with quercetin.")


def test_papers_q3_se_excluyen(sin_apis, monkeypatch):
    def evidencia(nombre, *a, **k):
        arts = [articulo("4001", "Media", cuartil="Q1"), articulo("4002", "Media", cuartil="Q3"),
                articulo("4003", "Media", cuartil=None)]
        return {"total": 3, "articulos": arts, "url_busqueda": "u", "criterios": CRITERIOS(3)}
    monkeypatch.setattr(criterios, "buscar_evidencia", evidencia)
    r = enfermedades.analizar_enfermedad("diabetes", proveedor=IAFalsa({}))
    pmids = {a["pmid"] for p in r["ranking"] for a in p["articulos"]}
    assert pmids == {"4001"}
    assert all(a.get("cuartil") in ("Q1", "Q2") for a in r["otras"]["articulos"])


def test_evidencias_por_planta_verificadas(sin_apis, monkeypatch):
    PAPERS["Moringa oleifera"] = [articulo("1002", "Baja", resumen=TEXTO_MORINGA), articulo("1003", "Baja")]
    try:
        respuesta = {**RESPUESTA, "evidencias": [
            {"planta": "Moringa oleifera", "actividad": "Hipoglucemiante", "mecanismo": "",
             "referencias": [
                 {"pmid": "1002", "fragmento": "leaf extract reduced fasting blood glucose in diabetic rats",
                  "termino": "blood glucose", "tipo_evidencia": "in vivo"},
                 # solo menciona la planta: no estudia la actividad en esta especie
                 {"pmid": "1003", "fragmento": "Resumen del estudio", "termino": "glucose"}]},
            {"planta": "Smallanthus sonchifolius", "actividad": "Antidiabética",
             "referencias": [{"pmid": "1002", "fragmento": "reduced fasting blood glucose", "termino": "glucose"}]}]}
        r = enfermedades.analizar_enfermedad("diabetes", proveedor=IAFalsa(respuesta))
    finally:
        PAPERS["Moringa oleifera"] = [articulo("1002", "Alta"), articulo("1003", "Media")]
    detalle = enfermedades.evidencias_por_planta(r)
    assert list(detalle) == ["Moringa oleifera"]  # el yacón citó un paper ajeno: descartado
    x = detalle["Moringa oleifera"][0]
    assert [ref["pmid"] for ref in x["referencias"]] == ["1002"]
    assert x["nivel"] == "In vivo" and x["evidencia"] == "Evidencia preclínica" and "no comprobada" in x["aviso"]
    assert x["mecanismo"] == "No reportado en el artículo"
    md = enfermedades.informe_a_markdown(r)
    assert "Evidencia por planta" in md and "Evidencia preclínica" in md
    assert informe_pdf.generar_pdf_enfermedad(r)[:5] == b"%PDF-"


def test_aviso_oncologico(sin_apis):
    r = enfermedades.analizar_enfermedad("cancer", proveedor=IAFalsa({}))
    assert enfermedades.AVISO_ONCOLOGIA in enfermedades.informe_a_markdown(r)
    assert enfermedades.AVISO_ONCOLOGIA not in enfermedades.informe_a_markdown(
        enfermedades.analizar_enfermedad("diabetes", proveedor=IAFalsa({})))


def test_resultado_guardado_anterior_carga_y_se_regenera(enfermedad_faringitis, monkeypatch, tmp_path):
    from servicios import cache
    import datetime as dt
    monkeypatch.setattr(cache, "CARPETA", tmp_path)
    viejo = {**enfermedad_faringitis, "generado": dt.datetime.now().isoformat(timespec="minutes")}
    viejo.pop("version", None)
    cache._guardar(cache._ruta("enfermedades", "faringitis"), viejo)
    # El formato anterior se sigue mostrando sin errores
    assert enfermedades.evidencias_por_planta(viejo) == {}
    assert "Faringitis" in enfermedades.informe_a_markdown(viejo)
    assert informe_pdf.generar_pdf_enfermedad(viejo)[:5] == b"%PDF-"
    nuevo = []
    monkeypatch.setattr(enfermedades, "analizar_enfermedad", lambda *a, **k: (nuevo.append(1) or {
        **viejo, "version": enfermedades.VERSION_CACHE}))
    r, de_cache = cache.obtener_enfermedad("faringitis")
    assert not de_cache and nuevo and r["version"] == enfermedades.VERSION_CACHE
    _, de_cache = cache.obtener_enfermedad("faringitis")
    assert de_cache and len(nuevo) == 1
