"""Construcción de la ficha con fuentes simuladas: fuentes caídas y ficha incompleta."""
import pytest

from fuentes import http, imagenes, pubmed, quimica, taxonomia
from ia.proveedores import ProveedorBase
from servicios import cache, catalogo, composicion, criterios, ficha

NOMBRE = "Minthostachys mollis"


class IAFalsa(ProveedorBase):
    nombre, modelo, disponible = "Falsa", "modelo-falso", True

    def generar_json(self, instrucciones, contenido):
        return {"resumen": "Resumen de prueba."}


@pytest.fixture
def fuentes(monkeypatch, ficha_muna):
    """Todas las fuentes externas responden con datos de la ficha de muña guardada (sin red)."""
    monkeypatch.setattr(taxonomia, "buscar_taxon", lambda n: dict(ficha_muna["taxonomia"]))
    monkeypatch.setattr(taxonomia, "nombres_comunes", lambda clave: dict(ficha_muna["nombres_comunes"]))
    monkeypatch.setattr(imagenes, "obtener_fotos", lambda *a: dict(ficha_muna["imagenes"]))
    monkeypatch.setattr(taxonomia, "ocurrencias_peru", lambda clave: dict(ficha_muna["habitat"]))
    monkeypatch.setattr(quimica, "compuestos_planta", lambda *a: [])
    monkeypatch.setattr(quimica, "verificar_compuestos", lambda c, corpus: c)
    monkeypatch.setattr(catalogo, "terminos_alternativos", lambda n, c: ["Minthostachys setosa"])
    monkeypatch.setattr(pubmed, "corpus_planta", lambda *a, **k: [])
    monkeypatch.setattr(criterios, "preparar", lambda arts, fallback_crossref=True: arts)
    monkeypatch.setattr(criterios, "buscar_evidencia",
                        lambda *a, **k: {"total": 0, "articulos": [], "criterios": {"c": 1}})
    monkeypatch.setattr(criterios, "buscar_secciones", lambda *a, **k: {"articulos": [], "criterios": {}})
    monkeypatch.setattr(composicion, "extraer", lambda *a, **k: ([], {}))
    monkeypatch.setattr(ficha, "obtener_proveedor", IAFalsa)
    return monkeypatch


def caida(*a, **k):
    raise http.ErrorFuente("Error de red: sin conexión")


SECCIONES = [("habitat", taxonomia, "ocurrencias_peru"), ("imagenes", imagenes, "obtener_fotos"),
             ("compuestos", quimica, "compuestos_planta")]


@pytest.mark.parametrize("seccion, modulo, funcion", SECCIONES)
def test_fuente_caida_marca_la_ficha_incompleta(fuentes, seccion, modulo, funcion):
    fuentes.setattr(modulo, funcion, caida)
    f = ficha.construir_ficha(NOMBRE, proveedor=IAFalsa())
    assert "sin conexión" in f["errores"][seccion]
    assert f["incompleto"] is True


@pytest.mark.parametrize("seccion, modulo, funcion", SECCIONES)
def test_ficha_incompleta_no_se_guarda_en_cache(fuentes, tmp_path, seccion, modulo, funcion):
    fuentes.setattr(cache, "CARPETA", tmp_path)
    fuentes.setattr(modulo, funcion, caida)
    f, del_cache = cache.obtener_ficha(NOMBRE)
    assert not del_cache and f["en_cache"] is False
    assert not list(tmp_path.glob("fichas/*.json"))


def test_ficha_con_todas_las_fuentes_se_guarda_completa(fuentes, tmp_path):
    fuentes.setattr(cache, "CARPETA", tmp_path)
    f, del_cache = cache.obtener_ficha(NOMBRE)
    assert f["errores"] == {} and f["incompleto"] is False and f["en_cache"] is True
    assert f["habitat"]["total_peru"] and f["imagenes"]["fotos"]
    assert [r.name for r in tmp_path.glob("fichas/*.json")] == ["minthostachys_mollis.json"]


# --- Consultas en paralelo -------------------------------------------------------
# Las barreras solo se abren si todas las partes corren a la vez: en secuencia, la primera espera
# hasta agotar el tiempo y lanza BrokenBarrierError (la prueba falla de forma determinista).
ESPERA_BARRERA = 5


def test_fuentes_independientes_se_consultan_en_paralelo(fuentes, ficha_muna):
    import threading
    barrera = threading.Barrier(4, timeout=ESPERA_BARRERA)

    def a_la_vez(valor):
        def fuente(*a, **k):
            barrera.wait()
            return valor
        return fuente
    fuentes.setattr(taxonomia, "nombres_comunes", a_la_vez(dict(ficha_muna["nombres_comunes"])))
    fuentes.setattr(imagenes, "obtener_fotos", a_la_vez(dict(ficha_muna["imagenes"])))
    fuentes.setattr(taxonomia, "ocurrencias_peru", a_la_vez(dict(ficha_muna["habitat"])))
    fuentes.setattr(quimica, "compuestos_planta", a_la_vez([]))
    f = ficha.construir_ficha(NOMBRE, proveedor=IAFalsa())
    assert f["errores"] == {}
    assert f["habitat"] == ficha_muna["habitat"] and f["imagenes"] == ficha_muna["imagenes"]
    assert f["nombres_comunes"] == ficha_muna["nombres_comunes"] and f["compuestos"] == []


class IAConAvisos(ProveedorBase):
    """Imita a Gemini: cada llamada reescribe `avisos` en el propio objeto."""
    nombre, modelo, disponible = "Falsa", "modelo-falso", True

    def __init__(self, barrera, composicion_lista):
        self.barrera, self.composicion_lista, self.avisos = barrera, composicion_lista, []

    def generar_json(self, instrucciones, contenido):
        self.avisos = ["principal"]
        self.barrera.wait()  # el análisis principal y la composición corren a la vez
        self.composicion_lista.wait(ESPERA_BARRERA)  # la composición ya escribió sus avisos
        return {"resumen": "Resumen de prueba."}


def test_composicion_por_origen_corre_en_paralelo_con_el_analisis_ia(fuentes):
    import threading
    barrera, lista = threading.Barrier(2, timeout=ESPERA_BARRERA), threading.Event()
    principal = IAConAvisos(barrera, lista)
    recibido = {}
    muestra = {"pmid": "1001", "compuesto": "pulegona", "valor": 12.5}

    def extraer(proveedor, articulos, nombre, progreso=None):
        recibido["proveedor"] = proveedor
        barrera.wait()
        proveedor.avisos = ["composicion"]  # Gemini reescribe avisos en cada llamada
        lista.set()
        return [muestra], {}
    fuentes.setattr(composicion, "extraer", extraer)
    f = ficha.construir_ficha(NOMBRE, proveedor=principal)
    assert f["composicion_origen"]["muestras"] == [muestra]
    # La composición usa su propia copia del proveedor: no pisa los avisos del análisis principal
    assert recibido["proveedor"] is not principal
    assert f["ia_avisos"] == ["principal"]


def test_progreso_solo_se_avisa_desde_el_hilo_que_construye_la_ficha(fuentes):
    import threading
    hilos = []

    def extraer(proveedor, articulos, nombre, progreso=None):
        if progreso:
            progreso("Composición por origen (IA): papers 1-2 de 2")
        return [], {}
    fuentes.setattr(composicion, "extraer", extraer)
    ficha.construir_ficha(NOMBRE, proveedor=IAFalsa(),
                          progreso=lambda paso: hilos.append(threading.current_thread() is threading.main_thread()))
    assert hilos and all(hilos)


def test_error_inesperado_en_la_composicion_se_propaga_como_antes(fuentes):
    def extraer(*a, **k):
        raise RuntimeError("fallo inesperado en la extracción")
    fuentes.setattr(composicion, "extraer", extraer)
    with pytest.raises(RuntimeError, match="fallo inesperado"):
        ficha.construir_ficha(NOMBRE, proveedor=IAFalsa())
