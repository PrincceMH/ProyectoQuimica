"""Páginas de Streamlit con AppTest, sin internet: catálogo, enfermedades y ficha."""
import json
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
    assert len(opciones) == 87 and "Respiratorias · COVID-19" in opciones
    assert "Metabólicas · 13.23 Diabetes tipo 2" in opciones
    assert [b.label for b in botones(at, "rapido_")][:3] == ["Resfriado común", "Gripe", "Diabetes tipo 2"]


def test_enfermedades_filtro_por_categoria_y_busqueda(app):
    at = app.switch_page("app_pages/enfermedades.py").run()
    at.selectbox(key="enf_categoria").set_value("Dermatológicas").run()
    opciones = at.selectbox(key="enf_clave").options
    assert opciones and all(o.startswith("Dermatológicas · ") for o in opciones)
    assert any("Psoriasis" in o for o in opciones)
    at.selectbox(key="enf_categoria").set_value(None).run()
    at.text_input(key="enf_buscar").set_value("Hypertension").run()  # nombre médico, en inglés
    assert at.selectbox(key="enf_clave").options == ["Cardiovasculares · 13.33 Hipertensión arterial"]
    at.text_input(key="enf_buscar").set_value("migrana").run()  # sin tilde
    assert [o.split(" · ")[0] for o in at.selectbox(key="enf_clave").options] == ["Neurológicas"]
    assert not errores(at)


def test_enfermedades_oncologia_muestra_el_aviso(app, monkeypatch, enfermedad_faringitis):
    from servicios import enfermedades
    cancer = {**enfermedad_faringitis, "enfermedad": catalogo.enfermedad("cancer")}
    monkeypatch.setattr(cache, "obtener_enfermedad", lambda c, *a, **k: (cancer, True))
    at = app.switch_page("app_pages/enfermedades.py").run()
    at.selectbox(key="enf_clave").set_value("cancer").run()
    assert not errores(at)
    assert any(enfermedades.AVISO_ONCOLOGIA in w.value for w in at.warning)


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
    assert [t.label for t in at.tabs if t.label[0].isdigit()] == ["1 · Taxonomía e imagen", "2 · Hábitat", "3 · Composición química",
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
    # Búsqueda completa solo en bases autorizadas
    assert [b.label for b in at.get("link_button") if "Búsqueda completa" in str(b.label)] == [
        "Búsqueda completa en PubMed"]


def test_ficha_elegir_registro_de_la_lista_muestra_ubicacion_y_enlaces(app):
    at = app.switch_page("app_pages/ficha.py").run()
    at.selectbox(key="sel_catalogo").set_value("Minthostachys mollis").run()
    lista = next(s for s in at.selectbox if str(s.key).startswith("lista_mapa_"))
    assert lista.value is None
    lista.set_value(0).run()
    assert not errores(at)
    textos = " ".join(m.value for m in at.markdown)
    assert "**Departamento:**" in textos and "**Coordenadas:**" in textos and "**Hábitat:**" in textos
    enlaces = {b.label: b.proto.url for b in at.get("link_button")}
    assert enlaces["Abrir en Google Maps"].startswith("https://www.google.com/maps/search/?api=1&query=")
    assert "Abrir en OpenStreetMap" in enlaces
    assert any('"zoom": 11' in m.proto.json for m in at.get("deck_gl_json_chart"))  # mapa centrado en el punto
    next(b for b in at.button if b.label == "Quitar selección").click().run()
    assert not errores(at) and not any("**Coordenadas:**" in m.value for m in at.markdown)


def test_ficha_sin_composicion_por_origen_muestra_el_aviso(app, monkeypatch, ficha_hercampuri):
    monkeypatch.setattr(cache, "obtener_ficha", lambda n, *a, **k: (ficha_hercampuri, True))
    at = app.switch_page("app_pages/ficha.py").run()
    at.selectbox(key="sel_catalogo").set_value("Gentianella alborosea").run()
    assert not errores(at)
    assert any("No se encontraron estudios que reporten la composición por región" in i.value for i in at.info)


def test_enfermedades_muestra_evidencia_por_planta(app, monkeypatch, enfermedad_faringitis):
    r = json.loads(json.dumps(enfermedad_faringitis))
    p = next(p for p in r["ranking"] if p["articulos"])
    r["ia"]["evidencias"] = [{"planta": p["nombre_cientifico"], "actividad": "Antibacteriana",
                              "principios_activos": "No reportado en el artículo", "mecanismo": "m",
                              "preparacion": "p", "resultados": "res", "toxicidad": "No reportado en el artículo",
                              "nivel": "In vitro", "evidencia": "Evidencia preclínica",
                              "aviso": "Actividad observada en laboratorio/modelo animal — no comprobada en humanos",
                              "referencias": [{"pmid": p["articulos"][0]["pmid"], "fragmento": "frase", "nivel": "In vitro"}]}]
    monkeypatch.setattr(cache, "obtener_enfermedad", lambda c, *a, **k: (r, True))
    at = app.switch_page("app_pages/enfermedades.py").run()
    at.selectbox(key="enf_clave").set_value("faringitis").run()
    assert not errores(at)
    textos = " ".join(m.value for m in at.markdown) + " ".join(c.value for c in at.caption)
    assert "Evidencia por planta" in textos and "Actividad farmacológica estudiada" in textos
    assert "no comprobada en humanos" in textos


def _buscar(at, texto):
    next(t for t in at.text_input if t.label.startswith("Buscar planta")).input(texto)
    return next(b for b in at.button if b.label == "Buscar").click().run()


def test_ficha_busqueda_sin_red_avisa_y_no_queda_en_cache(app, monkeypatch):
    def sin_red(texto):
        raise http.ErrorFuente("Error de red: sin conexión")
    monkeypatch.setattr(catalogo, "resolver_nombre", sin_red)
    at = _buscar(app.switch_page("app_pages/ficha.py").run(), "planta sin red 7f3a")
    assert not at.exception
    assert any("No se pudo conectar" in e.value for e in at.error)
    assert not any("Sin resultados" in w.value for w in at.warning)
    # Vuelve la red: la misma búsqueda se consulta otra vez (el fallo no quedó en caché)
    monkeypatch.setattr(catalogo, "resolver_nombre", lambda texto: [])
    at = _buscar(at, "planta sin red 7f3a")
    assert any("Sin resultados" in w.value for w in at.warning)
    assert not any("No se pudo conectar" in e.value for e in at.error)
