"""Conectores autorizados: estado sin claves, solo PubMed, límite diario de WoS, sellos, duplicados,
ventana de años dinámica, cuartiles por módulo, trazabilidad y constructor de consultas (sin internet)."""
import datetime as dt

import pytest

import config
from fuentes import bases, consultas, http, pubmed, sjr
from servicios import criterios
from tests.conftest import RespuestaFalsa

HOY = dt.date.today().year
SIN_CLAVES = {"ELSEVIER_API_KEY": "", "WOS_API_KEY": "", "NCBI_API_KEY": "", "NCBI_EMAIL": ""}


@pytest.fixture
def tabla_sjr(monkeypatch, tmp_path):
    archivo = tmp_path / "sjr.csv"
    archivo.write_text(
        "Rank;Sourceid;Title;Type;Issn;SJR;SJR Best Quartile;Categories\n"
        '1;1;Journal of Ethnopharmacology;journal;"03788741";1,1;Q1;"Pharmacology (Q1); Drug Discovery (Q1)"\n'
        '2;2;Revista Dos;journal;"12345678";0,8;Q2;Plant Science (Q2)\n'
        '3;3;Revista Tres;journal;"87654321";0,4;Q3;Chemistry (Q3)\n', encoding="utf-8")
    (tmp_path / "sjr_anio.txt").write_text("2024", encoding="utf-8")
    monkeypatch.setattr(sjr, "ARCHIVO", archivo)
    monkeypatch.setattr(sjr, "ARCHIVO_ANIO", tmp_path / "sjr_anio.txt")
    sjr.recargar()
    yield
    sjr.recargar()


def paper(pmid, issn, anio, doi="", titulo=None):
    return {"pmid": pmid, "titulo": titulo or f"Estudio {pmid}", "anio": anio, "issn": issn, "doi": doi,
            "nivel_evidencia": "Baja", "tipo_estudio": "In vitro / in silico", "resumen": "texto",
            "bases": ["PubMed"], "autores": ["Pérez A"], "revista": ""}


# --- Estado de los conectores ---
def test_estado_sin_claves_solo_pubmed_activa(monkeypatch):
    monkeypatch.setattr(config, "ajustes", lambda: SIN_CLAVES)
    e = bases.estado_conectores()
    assert {b: d["estado"] for b, d in e.items()} == {
        "PubMed": "Activa", "ScienceDirect": "Sin clave", "Web of Science": "Sin clave"}
    assert bases.activas() == ["PubMed"]
    assert all(d["consultas"] == 0 for d in e.values())
    # ningún valor del registro puede contener una clave
    monkeypatch.setattr(config, "ajustes", lambda: {**SIN_CLAVES, "WOS_API_KEY": "secreta123"})
    assert "secreta123" not in str(bases.estado_conectores())


def test_se_activa_solo_con_la_clave(monkeypatch):
    monkeypatch.setattr(config, "ajustes", lambda: {**SIN_CLAVES, "ELSEVIER_API_KEY": "k"})
    assert bases.activas() == ["PubMed", "ScienceDirect"]
    assert bases.estado()["ScienceDirect"] == "Activa" and bases.estado()["Web of Science"] == "Sin clave"


def test_errores_de_api_se_mapean_al_estado(monkeypatch):
    monkeypatch.setattr(config, "ajustes", lambda: {**SIN_CLAVES, "ELSEVIER_API_KEY": "k"})

    def falla(*a, **k):
        raise http.ErrorFuente("Acceso denegado (HTTP 401)", 401)

    monkeypatch.setattr(http, "pedir", falla)
    with pytest.raises(http.ErrorFuente):
        bases.buscar_sciencedirect("x", HOY - 7, HOY)
    e = bases.estado_conectores()["ScienceDirect"]
    assert e["estado"] == "Error de conexión" and "autenticación" in e["detalle"] and e["consultas"] == 1
    assert bases.motivo(http.ErrorFuente("x")) == "conexión (red o tiempo límite)"
    assert "acceso" in bases.motivo(http.ErrorFuente("x", 403))


def test_solo_pubmed_activa_no_consulta_otras_bases(monkeypatch, tabla_sjr):
    monkeypatch.setattr(config, "ajustes", lambda: SIN_CLAVES)
    monkeypatch.setattr(pubmed, "contar", lambda q, *a: 3)
    monkeypatch.setattr(pubmed, "buscar_candidatos", lambda q, desde, maximo=100: (
        1, [paper("1", ["0378-8741"], HOY - 1, doi="10.1016/j.jep.2025.1")]))
    monkeypatch.setattr(http, "pedir", lambda *a, **k: pytest.fail("no debe consultar bases sin clave"))
    r = criterios.buscar_evidencia("Planta x", [], None, "", 7, config.CUARTILES_FICHA, 1)
    c = r["criterios"]
    assert c["bases"] == ["PubMed"] and c["errores"] == {}
    assert c["estado_bases"]["ScienceDirect"] == "Sin clave"
    a = r["articulos"][0]
    assert [t for t, _ in bases.sellos(a)] == ["PubMed", "Elsevier — ScienceDirect sin verificar",
                                              "WoS: sin verificar"]
    reg = bases.estado_conectores()["PubMed"]
    assert reg["consultas"] == 1 and reg["ultima_ok"]


# --- Web of Science: caché y tope diario ---
def test_wos_limite_diario(monkeypatch):
    monkeypatch.setattr(config, "ajustes", lambda: {**SIN_CLAVES, "WOS_API_KEY": "k", "WOS_DAILY_LIMIT": 2})
    llamadas = []

    def pedir(metodo, url, **kw):
        llamadas.append(kw["params"]["q"])
        return RespuestaFalsa(200, {"hits": []}, headers={"X-RateLimit-Remaining-Day": "40"})

    monkeypatch.setattr(http, "pedir", pedir)
    bases.buscar_wos("a", HOY - 7, HOY)
    bases.buscar_wos("a", HOY - 7, HOY)  # caché: no cuenta
    bases.buscar_wos("b", HOY - 7, HOY)
    assert len(llamadas) == 2
    with pytest.raises(http.ErrorFuente, match="Límite de consultas alcanzado"):
        bases.buscar_wos("c", HOY - 7, HOY)
    assert len(llamadas) == 2  # al llegar al tope ya no se llama a la API
    e = bases.estado_conectores()["Web of Science"]
    assert e["estado"] == "Límite de consultas alcanzado" and e["consultas"] == 2 and e["restantes"] == 0


def test_wos_lee_cuota_restante_de_las_cabeceras(monkeypatch):
    monkeypatch.setattr(config, "ajustes", lambda: {**SIN_CLAVES, "WOS_API_KEY": "k"})
    monkeypatch.setattr(http, "pedir", lambda *a, **k: RespuestaFalsa(
        200, {"hits": []}, headers={"X-RateLimit-Remaining-Second": "4", "X-RateLimit-Remaining-Day": "17"}))
    bases.buscar_wos("a", HOY - 7, HOY)
    e = bases.estado_conectores()["Web of Science"]
    assert e["estado"] == "Activa" and e["restantes"] == 17 and e["cache"] == "Consulta en línea"
    assert bases.restantes_cabeceras({"X-RateLimit-Remaining-Second": "4"}) is None


def test_wos_429_se_registra_como_limite(monkeypatch):
    monkeypatch.setattr(config, "ajustes", lambda: {**SIN_CLAVES, "WOS_API_KEY": "k"})

    def falla(*a, **k):
        raise http.ErrorFuente("HTTP 429", 429)

    monkeypatch.setattr(http, "pedir", falla)
    with pytest.raises(http.ErrorFuente):
        bases.buscar_wos("a", HOY - 7, HOY)
    assert bases.estado()["Web of Science"] == "Límite de consultas alcanzado"


# --- Sellos de Elsevier y WoS ---
def test_sello_sciencedirect_solo_si_la_api_lo_devolvio():
    sin_verificar = bases.marcar_origen([paper("1", [], HOY, doi="10.1016/j.x.1")])[0]
    assert ("Elsevier — ScienceDirect sin verificar", "gray") in bases.sellos(sin_verificar)
    assert "ScienceDirect" not in [t for t, _ in bases.sellos(sin_verificar)]
    assert sin_verificar["url_doi"] == "https://doi.org/10.1016/j.x.1"
    verificado = bases.marcar_origen([{**paper("2", [], HOY, doi="10.1016/j.x.2"),
                                       "bases": ["ScienceDirect", "Web of Science"]}])[0]
    textos = [t for t, _ in bases.sellos(verificado)]
    assert "ScienceDirect" in textos and "Web of Science" in textos
    assert not any("sin verificar" in t for t in textos)
    otro = bases.marcar_origen([paper("3", [], HOY, doi="10.1002/x")])[0]
    assert [t for t, _ in bases.sellos(otro)] == ["PubMed", "WoS: sin verificar"]


# --- Duplicados ---
def test_duplicados_por_doi_luego_pmid_luego_titulo():
    pm = [paper("10", [], HOY, doi="10.1/A"), paper("11", [], HOY, titulo="Essential oil of Muña: GC-MS")]
    otras = [{**paper("", ["1234-5678"], HOY, doi="10.1/a"), "bases": ["Web of Science"]},
             {**paper("11", [], HOY, titulo="otro"), "bases": ["ScienceDirect"]},
             {**paper("", [], HOY, titulo="essential oil of muña gc ms"), "bases": ["ScienceDirect"]},
             {**paper("", [], HOY, doi="10.9/nuevo", titulo="Nuevo"), "bases": ["ScienceDirect"]}]
    unidos = bases.fusionar(pm, otras)
    assert len(unidos) == 3
    assert set(unidos[0]["bases"]) == {"PubMed", "Web of Science"} and unidos[0]["issn"] == ["1234-5678"]
    assert set(unidos[1]["bases"]) == {"PubMed", "ScienceDirect"}


# --- Ventana de años y cuartiles por módulo ---
def test_ventana_prioriza_5_anios_y_amplia_a_7(tabla_sjr):
    papers = criterios.preparar([paper("1", ["0378-8741"], HOY - 2), paper("2", ["1234-5678"], HOY - 6),
                                 paper("3", ["1234-5678"], HOY - 8)], fallback_crossref=False)
    cumplen, anios = criterios.ventana_dinamica(papers, config.CUARTILES_FICHA, minimo=1)
    assert [a["pmid"] for a in cumplen] == ["1"] and anios == 5
    cumplen, anios = criterios.ventana_dinamica(papers, config.CUARTILES_FICHA, minimo=2)
    assert [a["pmid"] for a in cumplen] == ["1", "2"] and anios == 7
    assert criterios.anio_desde(5) == dt.date.today().year - 5  # años calculados con la fecha actual


def test_buscar_evidencia_informa_la_ventana_usada(tabla_sjr, monkeypatch):
    monkeypatch.setattr(config, "ajustes", lambda: SIN_CLAVES)
    monkeypatch.setattr(pubmed, "contar", lambda q, *a: 9)
    monkeypatch.setattr(pubmed, "buscar_candidatos", lambda q, desde, maximo=100: (
        2, [paper("1", ["0378-8741"], HOY - 1), paper("2", ["0378-8741"], HOY - 2)]))
    r = criterios.buscar_evidencia("Planta x", [], None, "", 7, config.CUARTILES_FICHA, 2)
    assert r["criterios"]["anio_desde"] == HOY - 5 and len(r["articulos"]) == 2


def test_cuartiles_por_modulo(tabla_sjr):
    for m in ("composicion", "regional", "principios_activos", "extraccion", "instrumentacion"):
        assert criterios.criterio_modulo(m)["cuartiles"] == ("Q1", "Q2", "Q3")
    for m in ("propiedades", "enfermedad"):
        assert criterios.criterio_modulo(m)["cuartiles"] == ("Q1", "Q2")
    assert all(criterios.criterio_modulo(m)["anios"] == 7 for m in criterios.CRITERIOS_MODULO)
    papers = criterios.preparar([paper("1", ["0378-8741"], HOY), paper("2", ["1234-5678"], HOY),
                                 paper("3", ["8765-4321"], HOY), paper("4", ["9999-9999"], HOY)],
                                fallback_crossref=False)
    comp, _ = criterios.filtrar_modulo(papers, "composicion", 1)
    prop, _ = criterios.filtrar_modulo(papers, "propiedades", 1)
    assert [a["pmid"] for a in comp] == ["1", "2", "3"] and [a["pmid"] for a in prop] == ["1", "2"]
    with pytest.raises(ValueError):
        criterios.criterio_modulo("inventado")


def test_cuartil_con_fuente_anio_y_categoria(tabla_sjr):
    a = criterios.preparar([paper("1", ["0378-8741"], HOY)], fallback_crossref=False)[0]
    assert (a["cuartil"], a["cuartil_fuente"], a["cuartil_anio"]) == ("Q1", "SCImago Journal Rank", 2024)
    assert a["cuartil_categoria"] == "Pharmacology (Q1); Drug Discovery (Q1)"
    # sin ISSN se identifica por el nombre de la revista
    b = criterios.preparar([{**paper("2", [], HOY), "revista": "Journal of ethnopharmacology"}],
                           fallback_crossref=False)[0]
    assert b["cuartil"] == "Q1"


def test_sin_lista_sjr_todo_queda_sin_cuartil_y_se_avisa(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ajustes", lambda: SIN_CLAVES)
    monkeypatch.setattr(sjr, "ARCHIVO", tmp_path / "no_existe.csv")
    sjr.recargar()
    monkeypatch.setattr(pubmed, "contar", lambda q, *a: 1)
    monkeypatch.setattr(pubmed, "buscar_candidatos", lambda q, desde, maximo=100: (
        1, [paper("1", ["0378-8741"], HOY)]))
    r = criterios.buscar_evidencia("Planta x", [], None, "", 7, config.CUARTILES_FICHA, 1)
    assert r["articulos"] == [] and r["criterios"]["sjr_disponible"] is False
    sjr.recargar()


# --- Trazabilidad ---
def test_trazabilidad_completa_con_no_reportado():
    a = bases.marcar_origen([{"pmid": "5", "titulo": "T", "doi": "", "bases": [], "anio": None}])[0]
    t = bases.trazabilidad(a)
    assert t["PMID"] == "5" and t["Bases de procedencia"] == "PubMed"
    assert t["DOI"] == "No reportado en el artículo" and t["Año"] == "No reportado en el artículo"
    assert set(t) >= {"Título original", "Autores", "Revista", "ISSN", "Cuartil", "Fuente del cuartil",
                      "Año del cuartil", "Categoría", "Enlace directo", "Tipo de estudio", "Origen del dato"}


# --- Constructor de consultas ---
def test_consulta_por_seccion_y_sintaxis_de_cada_base():
    q = consultas.consultas_seccion("Minthostachys mollis", ["Minthostachys mollis", "Bystropogon mollis"],
                                    "aceites")
    assert q["PubMed"].startswith('("Minthostachys mollis"[tiab] OR "Bystropogon mollis"[tiab]) AND '
                                  '("essential oil"[tiab] OR "volatile compounds"[tiab])')
    assert "english[Language]" in q["PubMed"]
    assert q["ScienceDirect"] == ('("Minthostachys mollis" OR "Bystropogon mollis") AND '
                                  '("essential oil" OR "volatile compounds")')
    assert q["Web of Science"].startswith('TS=("Minthostachys mollis" OR "Bystropogon mollis") AND TS=(')
    assert "Junin" in consultas.terminos("geografia") and "Peru" in consultas.terminos("geografia")
    assert set(consultas.TERMINOS) == {"composicion", "principios_activos", "terpenos", "aceites", "extraccion",
                                       "instrumentacion", "geografia", "calidad", "propiedades", "enfermedad"}
    with pytest.raises(ValueError):
        consultas.consulta_seccion("X y", [], "aceites", "Otra base")


def test_contar_consulta_desde_varios_hilos_no_pierde_consultas():
    import threading

    def contar():
        for _ in range(25):
            bases.contar_consulta(bases.PUBMED)
    hilos = [threading.Thread(target=contar) for _ in range(8)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert bases.consultas_hoy(bases.PUBMED) == 200
