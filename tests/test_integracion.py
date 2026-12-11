"""Integración de punta a punta (sin internet): ficha y enfermedad con solo PubMed, filtros de antigüedad y
cuartil por módulo con el año actual simulado, mensajes sin evidencia y contenido del informe PDF."""
import datetime as dt
import json
from types import SimpleNamespace

import pytest

import config
from fuentes import bases, http, imagenes, pubmed, quimica, taxonomia
from ia.proveedores import ProveedorBase
from servicios import catalogo, composicion, criterios, enfermedades, ficha, informe_pdf
from tests.test_bases import SIN_CLAVES, tabla_sjr  # noqa: F401  (fixture de la tabla SJR)

ANIO = 2031  # año «actual» simulado: el filtro de antigüedad no puede depender de años fijos
NOMBRE = "Planta xus"
RESUMEN = (f"{NOMBRE} essential oil showed antibacterial activity against Staphylococcus aureus in vitro. "
           "Chemical composition by GC-MS.")
Q1, Q3, SIN_Q = ["0378-8741"], ["8765-4321"], ["9999-9999"]


def paper(pmid, issn, anio, doi=""):
    return {"pmid": pmid, "titulo": f"Essential oil composition {pmid}", "autores": ["Pérez A"],
            "revista": "Revista", "anio": anio, "issn": issn, "doi": doi, "resumen": RESUMEN, "idioma": "Inglés",
            "tipo_estudio": "In vitro / in silico", "nivel_evidencia": "Baja", "tipos_publicacion": [], "mesh": [],
            "bases": ["PubMed"], "url_pubmed": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"}


RECIENTE_Q1 = paper("3000101", Q1, ANIO - 2, doi="10.1016/j.jep.2029.1")
RECIENTE_Q3 = paper("3000102", Q3, ANIO - 1)
ANTIGUO_Q1 = paper("3000103", Q1, ANIO - 8)  # más de 7 años
SIN_CUARTIL = paper("3000104", SIN_Q, ANIO - 1)


class _Hoy(dt.date):
    @classmethod
    def today(cls):
        return cls(ANIO, 6, 1)


class IAFalsa(ProveedorBase):
    nombre, modelo, disponible = "Falsa", "modelo-falso", True

    def __init__(self):
        self.papers_propiedades = []

    def generar_json(self, instrucciones, contenido):
        datos = json.loads(contenido.split("DATOS:\n", 1)[1])
        self.papers_propiedades = [p["pmid"] for p in datos["papers_propiedades"]]
        ref = {"fragmento": "essential oil showed antibacterial activity against Staphylococcus aureus",
               "fragmento_es": "x", "termino": "antibacterial", "tipo_evidencia": "in vitro"}
        return {"propiedades": [{"propiedad": "Antibacteriana", "descripcion": "d",
                                 "referencias": [{**ref, "pmid": "3000101"}, {**ref, "pmid": "3000102"}]}]}


@pytest.fixture
def entorno(monkeypatch, tabla_sjr):  # noqa: F811
    """Solo PubMed (sin claves de Elsevier ni WoS), fuentes simuladas y fecha actual fija en ANIO."""
    monkeypatch.setattr(config, "ajustes", lambda: SIN_CLAVES)
    monkeypatch.setattr(criterios, "dt", SimpleNamespace(date=_Hoy, datetime=dt.datetime))
    monkeypatch.setattr(http, "pedir", lambda *a, **k: pytest.fail("no debe consultar ScienceDirect ni WoS"))
    monkeypatch.setattr(http, "get_bytes", lambda *a, **k: (_ for _ in ()).throw(http.ErrorFuente("sin red")))
    monkeypatch.setattr(taxonomia, "buscar_taxon", lambda n: {"nombre_aceptado": n, "clave_gbif": None})
    monkeypatch.setattr(imagenes, "obtener_fotos", lambda *a: {"fotos": [], "url_taxon": None})
    monkeypatch.setattr(quimica, "compuestos_planta", lambda *a: [])
    monkeypatch.setattr(quimica, "verificar_compuestos", lambda c, corpus: c)
    monkeypatch.setattr(catalogo, "terminos_alternativos", lambda n, c: [])
    monkeypatch.setattr(pubmed, "contar", lambda q, *a: 4)
    estado = SimpleNamespace(papers=[], composicion=[])

    def papers():
        return [dict(p) for p in estado.papers]

    monkeypatch.setattr(pubmed, "buscar_candidatos", lambda q, desde, maximo=100: (len(estado.papers), papers()))
    monkeypatch.setattr(pubmed, "corpus_planta", lambda *a, **k: papers())

    def extraer(proveedor, articulos, nombre, progreso=None):
        estado.composicion = [a["pmid"] for a in articulos]
        return [], {}

    monkeypatch.setattr(composicion, "extraer", extraer)
    return estado


@pytest.fixture
def textos_pdf(monkeypatch):
    """Texto escrito en el PDF (fpdf2 comprime el contenido: se registra al escribirlo)."""
    textos = []
    for metodo in ("seccion", "subtitulo", "parrafo"):
        def espia(self, texto, *a, _original=getattr(informe_pdf.Informe, metodo), **k):
            textos.append(str(texto))
            return _original(self, texto, *a, **k)
        monkeypatch.setattr(informe_pdf.Informe, metodo, espia)
    original_tabla = informe_pdf.Informe.tabla

    def tabla(self, filas, *a, **k):
        textos.extend(" | ".join(str(c) for c in fila) for fila in filas)
        return original_tabla(self, filas, *a, **k)

    monkeypatch.setattr(informe_pdf.Informe, "tabla", tabla)
    return textos


# (a) + (b) Ficha completa con solo PubMed activo
def test_ficha_solo_pubmed_con_filtros_por_modulo(entorno):
    entorno.papers = [RECIENTE_Q1, RECIENTE_Q3, ANTIGUO_Q1, SIN_CUARTIL]
    ia = IAFalsa()
    f = ficha.construir_ficha(NOMBRE, proveedor=ia)

    assert not f["incompleto"] and not {"papers", "corpus", "taxonomia"} & set(f["errores"])
    for c in (f["criterios"], f["criterios_propiedades"], f["composicion_origen"]["criterios"]):
        assert c["bases"] == ["PubMed"]  # nunca se afirma una búsqueda en ScienceDirect o WoS
        assert c["estado_bases"] == {"PubMed": "Activa", "ScienceDirect": "Sin clave", "Web of Science": "Sin clave"}
    md = ficha.ficha_a_markdown(f)
    assert "Bases consultadas: PubMed\n" in md + "\n" and "Bases consultadas: PubMed," not in md

    # Antigüedad dinámica: ventana de 7 años desde el año simulado; el paper de hace 8 años queda fuera
    assert f["criterios"]["anio_desde"] == ANIO - 7 and f["criterios"]["anio_hasta"] == ANIO
    mostrados = {a["pmid"]: a for a in f["papers"]["articulos"]}
    assert set(mostrados) == {"3000101", "3000102"}  # ficha general Q1-Q3; sin cuartil verificado se excluye
    assert [t for t, _ in bases.sellos(mostrados["3000101"])] == [
        "PubMed", "Elsevier — ScienceDirect sin verificar", "WoS: sin verificar"]

    # Cuartil por módulo: el Q3 entra en composición, pero no en propiedades
    assert set(entorno.composicion) == {"3000101", "3000102"}
    assert ia.papers_propiedades == ["3000101"]
    props = f["ia"]["propiedades"]
    assert [r["pmid"] for r in props[0]["referencias"]] == ["3000101"] and set(f["referencias"]) == {"3000101"}


def test_enfermedad_excluye_q3_y_papers_antiguos(entorno):
    entorno.papers = [RECIENTE_Q1, RECIENTE_Q3, ANTIGUO_Q1]
    sin_ia = SimpleNamespace(disponible=False, descripcion=lambda: "Sin IA")
    r = enfermedades.analizar_enfermedad("faringitis", proveedor=sin_ia)
    citados = {a["pmid"] for p in r["ranking"] for a in p["articulos"]} | {a["pmid"] for a in r["otras"]["articulos"]}
    assert citados == {"3000101"}
    assert r["criterios"]["bases"] == ["PubMed"] and r["criterios"]["anio_hasta"] == ANIO


# (c) Sin evidencia: mensajes exactos y ningún número inventado
def test_sin_evidencia_mensajes_exactos_y_sin_cifras(entorno, textos_pdf):
    entorno.papers = [ANTIGUO_Q1, SIN_CUARTIL]
    f = ficha.construir_ficha(NOMBRE, proveedor=IAFalsa())
    assert f["papers"]["articulos"] == [] and f["sin_evidencia"] and f["ia"]["propiedades"] == []
    assert f["kpi"]["papers"] == 0 and f["kpi"]["mejor_nivel"] == "Sin datos" and f["kpi"]["compuestos"] == 0
    assert f["composicion_origen"]["muestras"] == [] and entorno.composicion == []
    mensaje = "No se encontró evidencia científica suficiente bajo los criterios de búsqueda establecidos"
    assert mensaje in ficha.ficha_a_markdown(f)
    an = composicion.analizar(f["composicion_origen"]["muestras"], "pulegone")
    dep = an["departamentos"]
    assert dep["destacado"] is None and dep["mapa"] == {} and dep["mensaje"] == (
        "No se encontró evidencia científica suficiente para determinar qué departamento del Perú presenta la "
        "mayor concentración de este compuesto")
    assert all(q["filas"] == [] and q["mensaje"] == mensaje for q in an["calidad"])
    assert informe_pdf.generar_pdf(f)[:5] == b"%PDF-"
    assert mensaje + "." in textos_pdf

    textos_pdf.clear()
    sin_ia = SimpleNamespace(disponible=False, descripcion=lambda: "Sin IA")
    r = enfermedades.analizar_enfermedad("faringitis", proveedor=sin_ia)
    assert all(p["papers"] == 0 and p["mejor_nivel"] == "Sin datos" and not p["articulos"] for p in r["ranking"])
    assert informe_pdf.generar_pdf_enfermedad(r)[:5] == b"%PDF-" and mensaje + "." in textos_pdf


# (d) Informe PDF con composición, hábitat, propiedades y una enfermedad
def test_pdf_incluye_secciones_y_referencias_enlazadas(ficha_muna, enfermedad_faringitis, monkeypatch,
                                                      textos_pdf):
    monkeypatch.setattr(http, "get_bytes", lambda *a, **k: (_ for _ in ()).throw(http.ErrorFuente("sin red")))
    ficha_muna["papers"]["articulos"][0].update(cuartil_fuente="SCImago Journal Rank", cuartil_anio=2024)
    assert informe_pdf.generar_pdf(ficha_muna)[:5] == b"%PDF-"
    texto = "\n".join(textos_pdf)
    for titulo in ("2. Hábitat y distribución en el Perú", "Departamentos con más registros (GBIF)",
                   "3. Composición química", "Principios activos mayoritarios", "Comparación por departamento del Perú",
                   "Calidad (dimensiones separadas)", "Tipo de muestra y técnicas de extracción",
                   "Instrumentación analítica", "5. Propiedades curativas con respaldo científico",
                   "6. Evidencia científica", "Referencias (Vancouver)", ficha.AVISO_MEDICO):
        assert titulo in textos_pdf, titulo
    assert "terpenos y terpenoides" in texto  # comparación de terpenos (resultado o mensaje)
    assert "Departamento | Registros" in texto
    assert "Q1 (SCImago Journal Rank 2024)" in texto  # cuartil verificado con fuente y año
    vancouver = [t for t in textos_pdf if t[:2] == "1." and "Cuartil:" in t]
    assert vancouver and "Nivel de evidencia:" in vancouver[0] and "Disponible en: https://" in vancouver[0]
    assert any(t.startswith("[1] ") and "https://pubmed.ncbi.nlm.nih.gov/" in t for t in textos_pdf)

    textos_pdf.clear()
    assert informe_pdf.generar_pdf_enfermedad(enfermedad_faringitis)[:5] == b"%PDF-"
    assert "1. Ranking de plantas por evidencia" in textos_pdf and "Referencias (Vancouver)" in textos_pdf
    assert any(t.startswith("1. ") and "Disponible en: https://" in t for t in textos_pdf)
