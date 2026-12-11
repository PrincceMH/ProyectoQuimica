"""Páginas de Streamlit con AppTest, sin internet: catálogo, enfermedades y ficha."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from fuentes import http
from servicios import cache, catalogo

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def errores(at):
    return [e.value for e in at.exception] + [e.value for e in at.error]


def botones(at, prefijo):
    return [b for b in at.button if b.key and b.key.startswith(prefijo)]


def conteo(at):
    return next(m.value for m in at.markdown if m.value.startswith("Mostrando"))


@pytest.fixture
def app(monkeypatch, ficha_muna, enfermedad_faringitis):
    """App con la caché y las fotos simuladas (ninguna consulta de red)."""
    foto = {"id": 1, "url": "https://ejemplo.org/f.jpg", "autor": "(c) Ana, algunos derechos (CC BY)",
            "licencia": "CC BY", "enlace": "https://ejemplo.org/1", "fuente": "iNaturalist"}
    monkeypatch.setattr(cache, "fotos_catalogo", lambda dias=30: {n: foto for n in catalogo.cargar_plantas()["nombre_cientifico"]})
    monkeypatch.setattr(cache, "fichas_disponibles", lambda dias=7: [
        {"nombre_cientifico": "Minthostachys mollis", "nombre_comun": "Muña", "generado": "2026-12-10T19:01"}])
    monkeypatch.setattr(cache, "obtener_ficha", lambda n, *a, **k: (ficha_muna, True))
    monkeypatch.setattr(cache, "obtener_enfermedad", lambda c, *a, **k: (enfermedad_faringitis, True))
    def sin_red(*a, **k):  # la imagen 2D de PubChem no está disponible: la ficha lo tolera
        raise http.ErrorFuente("sin red")
    monkeypatch.setattr(http, "get_bytes", sin_red)
    at = AppTest.from_file(APP, default_timeout=120)
    at.run()
    assert not errores(at)
    return at


# --- Catálogo ---------------------------------------------------------------
def test_catalogo_muestra_las_50_plantas(app):
    at = app.switch_page("app_pages/catalogo.py").run()
    assert not errores(at)
    assert "50** de 50" in conteo(at) and len(botones(at, "ver_")) == 50


def test_catalogo_filtros(app):
    at = app.switch_page("app_pages/catalogo.py").run()
    at.text_input(key="cat_texto").set_value("muña").run()
    assert [b.key for b in botones(at, "ver_")] == ["ver_Minthostachys mollis"]
    at.text_input(key="cat_texto").set_value("").run()
    at.session_state["cat_origen"] = "Nativa"
    at.run()
    assert "27** de 50" in conteo(at)
    at.session_state["cat_origen"] = None
    at.session_state["cat_regiones"] = ["Costa"]
    at.run()
    assert "9** de 50" in conteo(at)
    at.session_state["cat_regiones"] = []
    at.selectbox(key="cat_enfermedad").set_value("resfrios").run()
    assert "10** de 50" in conteo(at)


def test_catalogo_sin_resultados_y_limpiar(app):
    at = app.switch_page("app_pages/catalogo.py").run()
    at.text_input(key="cat_texto").set_value("zzzz").run()
    assert "0** de 50" in conteo(at) and at.info
    next(b for b in at.button if b.label == "Limpiar filtros").click().run()
    assert "50** de 50" in conteo(at)


def test_catalogo_ver_ficha_abre_la_ficha(app):
    at = app.switch_page("app_pages/catalogo.py").run()
    botones(at, "ver_Minthostachys")[0].click().run()
    assert not errores(at)
    assert at.session_state["objetivo"] == "Minthostachys mollis"
    assert [m.label for m in at.metric][:2] == ["Papers", "Evidencia máx."]


def test_catalogo_marca_las_fichas_listas(app):
    at = app.switch_page("app_pages/catalogo.py").run()
    assert sum("Ficha disponible" in m.value for m in at.markdown) == 1


# --- Enfermedades -----------------------------------------------------------
def test_enfermedades_selector_agrupado_y_accesos_rapidos(app):
    at = app.switch_page("app_pages/enfermedades.py").run()
    assert not errores(at)
    opciones = at.selectbox(key="enf_clave").options
    assert len(opciones) == 81 and "Respiratorio · COVID-19" in opciones
    assert "Metabólico · 13.23 Diabetes tipo 2" in opciones
    assert [b.label for b in botones(at, "rapido_")][:3] == ["Resfriado común", "Gripe", "Diabetes tipo 2"]


def test_enfermedades_muestra_ranking_plan_y_alarmas(app):
    at = app.switch_page("app_pages/enfermedades.py").run()
    botones(at, "rapido_faringitis")[0].click().run()
    assert not errores(at)
    assert at.session_state["enf_clave"] == "faringitis"
    assert [m.label for m in at.metric] == ["Plantas evaluadas", "Con evidencia", "Papers (criterios)", "Evidencia máx."]
    assert len(botones(at, "enf_ver_")) == 8
    textos = " ".join(m.value for m in at.markdown)
    assert "13.53" not in textos and "Faringitis" in textos
    assert "Plan de acción educativo" in textos and "Señales de alarma" in textos
    assert any("Evaluación médica" in m.value for m in at.markdown)
    assert {b.label for b in at.get("download_button")} >= {"Descargar informe PDF", "Descargar informe (.md)"}


def test_enfermedades_ver_ficha(app):
    at = app.switch_page("app_pages/enfermedades.py").run()
    at.selectbox(key="enf_clave").set_value("faringitis").run()
    botones(at, "enf_ver_")[0].click().run()
    assert not errores(at) and at.session_state["objetivo"]
    assert len(at.metric) >= 5  # se abrió la ficha


def test_enfermedades_tema_sin_plantas(app, monkeypatch):
    vacio = {"enfermedad": catalogo.enfermedad("acidosis"), "libro": "L", "errores": {}, "generado": "2026-12-10T10:00",
             "ia_proveedor": "x", "ia": {}, "ia_descartadas": [], "ranking": [], "otras": {"total": 0, "articulos": []}}
    monkeypatch.setattr(cache, "obtener_enfermedad", lambda c, *a, **k: (vacio, True))
    at = app.switch_page("app_pages/enfermedades.py").run()
    at.selectbox(key="enf_clave").set_value("acidosis").run()
    assert not errores(at)
    assert any("Ninguna planta del catálogo" in i.value for i in at.info)


# --- Ficha ------------------------------------------------------------------
def test_ficha_muestra_seis_pestanas_y_kpis_cortos(app):
    at = app.switch_page("app_pages/ficha.py").run()
    at.selectbox(key="sel_catalogo").set_value("Minthostachys mollis").run()
    assert not errores(at)
    assert [t.label for t in at.tabs][:6] == ["1 · Taxonomía e imagen", "2 · Hábitat", "3 · Composición química",
                                              "4 · Estructura", "5 · Propiedades", "6 · Evidencia científica"]
    assert [m.label for m in at.metric][:5] == ["Papers", "Evidencia máx.", "Compuestos", "Registros Perú", "Altitud"]


def test_ficha_con_pocos_datos_muestra_el_sello(app, monkeypatch, ficha_hercampuri):
    monkeypatch.setattr(cache, "obtener_ficha", lambda n, *a, **k: (ficha_hercampuri, True))
    at = app.switch_page("app_pages/ficha.py").run()
    at.selectbox(key="sel_catalogo").set_value("Gentianella alborosea").run()
    assert not errores(at)
    assert any("Datos limitados" in m.value for m in at.markdown)


def test_ficha_completa_no_muestra_datos_limitados(app):
    at = app.switch_page("app_pages/ficha.py").run()
    at.selectbox(key="sel_catalogo").set_value("Minthostachys mollis").run()
    assert not any("Datos limitados" in m.value for m in at.markdown)


def test_barra_lateral_solo_muestra_ia_activa(app):
    textos = " ".join(m.value for m in app.sidebar.markdown)
    assert "IA activa" in textos or "IA desactivada" in textos
    assert [e.label for e in app.sidebar.expander] == ["Detalles técnicos"]


def test_ficha_muestra_criterios_composicion_por_origen_y_bibliografia(app):
    at = app.switch_page("app_pages/ficha.py").run()
    at.selectbox(key="sel_catalogo").set_value("Minthostachys mollis").run()
    assert not errores(at)
    textos = " ".join(m.value for m in at.markdown)
    assert "Criterios de búsqueda" in textos and "Composición según el lugar de origen" in textos
    assert "Terpenos y terpenoides por departamento" in textos and "Calidad según principios activos" in textos
    assert any("Traducción: El extracto mostró" in c.value for c in at.caption)
    assert any("Q1" in c.value and "PubMed" in c.value for c in at.caption)  # referencia con cuartil y base
    assert len(at.get("deck_gl_json_chart")) >= 2  # mapa de registros y mapa de contenido
    assert not any("Google Académico" in str(b.label) or "SciELO" in str(b.label) for b in at.get("link_button"))


def test_ficha_sin_composicion_por_origen_muestra_el_aviso(app, monkeypatch, ficha_hercampuri):
    monkeypatch.setattr(cache, "obtener_ficha", lambda n, *a, **k: (ficha_hercampuri, True))
    at = app.switch_page("app_pages/ficha.py").run()
    at.selectbox(key="sel_catalogo").set_value("Gentianella alborosea").run()
    assert not errores(at)
    assert any("No se encontraron estudios que reporten la composición por región" in i.value for i in at.info)
