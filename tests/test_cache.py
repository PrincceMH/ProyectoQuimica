"""Caché en disco: vigencia, no guardar fichas sin IA y fotos del catálogo (simuladas)."""
import datetime as dt
import json

import pytest

from fuentes import http, imagenes
from servicios import cache, enfermedades, ficha


@pytest.fixture
def carpeta(monkeypatch, tmp_path):
    monkeypatch.setattr(cache, "CARPETA", tmp_path)
    return tmp_path


def test_ficha_se_guarda_y_se_lee_de_la_cache(carpeta, monkeypatch):
    llamadas = []

    def construir(nombre, *a, **k):
        llamadas.append(nombre)
        return {"nombre_cientifico": nombre, "nombre_consultado": nombre, "taxonomia": {"familia": "F"},
                "errores": {}, "criterios": {"cumplen": 1},
                "generado": dt.datetime.now().isoformat(timespec="minutes")}
    monkeypatch.setattr(ficha, "construir_ficha", construir)
    f1, de_cache1 = cache.obtener_ficha("Planta uno")
    f2, de_cache2 = cache.obtener_ficha("Planta uno")
    assert (de_cache1, de_cache2) == (False, True) and len(llamadas) == 1
    cache.obtener_ficha("Planta uno", forzar=True)
    assert len(llamadas) == 2


def test_no_se_guarda_si_la_ia_fallo(carpeta, monkeypatch):
    monkeypatch.setattr(ficha, "construir_ficha", lambda n, *a, **k: {
        "nombre_cientifico": n, "nombre_consultado": n, "taxonomia": {"familia": "F"},
        "errores": {"ia": "503"}, "ia_avisos": ["m: HTTP 503"],
        "generado": dt.datetime.now().isoformat(timespec="minutes")})
    f, de_cache = cache.obtener_ficha("Planta dos")
    assert not de_cache and f["en_cache"] is False
    assert not (carpeta / "fichas").exists() or not list((carpeta / "fichas").glob("*.json"))


def test_ia_fallo():
    assert cache.ia_fallo({"ia_avisos": [], "errores": {"ia": "x"}})
    assert not cache.ia_fallo({"errores": {"ia": "x"}})  # modo SinIA no es una falla
    assert not cache.ia_fallo({"ia_avisos": [], "errores": {}})


def test_la_cache_vencida_se_ignora(carpeta):
    ruta = cache._ruta("fichas", "vieja")
    vieja = (dt.datetime.now() - dt.timedelta(days=cache.DIAS_VIGENCIA + 1)).isoformat(timespec="minutes")
    cache._guardar(ruta, {"generado": vieja, "x": 1})
    assert cache._leer(ruta, cache.DIAS_VIGENCIA) is None
    cache._guardar(ruta, {"generado": dt.datetime.now().isoformat(timespec="minutes"), "x": 1})
    assert cache._leer(ruta, cache.DIAS_VIGENCIA)["x"] == 1


def test_enfermedad_usa_la_cache(carpeta, monkeypatch):
    n = []
    monkeypatch.setattr(enfermedades, "analizar_enfermedad", lambda *a, **k: (n.append(1) or {
        "generado": dt.datetime.now().isoformat(timespec="minutes"), "ranking": [], "errores": {},
        "criterios": {"cumplen": 1}}))
    cache.obtener_enfermedad("diabetes")
    _, de_cache = cache.obtener_enfermedad("diabetes")
    assert de_cache and len(n) == 1


def test_fotos_del_catalogo_en_paralelo_y_guardadas(carpeta, monkeypatch):
    pedidas = []

    def foto(nombre, id_foto=None):
        pedidas.append(nombre)
        return {"id": 1, "url": f"https://x/{nombre}.jpg", "autor": "a", "licencia": "CC BY"}
    monkeypatch.setattr(imagenes, "foto_catalogo", foto)
    fotos = cache.fotos_catalogo()
    assert len(fotos) == 50 and all(fotos.values()) and len(pedidas) == 50
    cache.fotos_catalogo()  # segunda vez: todo sale del archivo guardado
    assert len(pedidas) == 50
    assert (carpeta / "fotos_catalogo.json").exists()


def test_error_de_red_en_una_foto_no_se_guarda(carpeta, monkeypatch):
    def foto(nombre, id_foto=None):
        if nombre == "Minthostachys mollis":
            raise http.ErrorFuente("sin red")
        return {"id": 1, "url": "https://x/f.jpg", "autor": "a", "licencia": "CC BY"}
    monkeypatch.setattr(imagenes, "foto_catalogo", foto)
    fotos = cache.fotos_catalogo()
    assert fotos["Minthostachys mollis"] is None
    guardadas = json.loads((carpeta / "fotos_catalogo.json").read_text(encoding="utf-8"))
    assert "Minthostachys mollis" not in guardadas


def test_coincidencia_por_sinonimo_en_inaturalist():
    assert imagenes._coincide({"name": "Citrus × aurantiifolia"}, "Citrus aurantiifolia")
    assert imagenes._coincide({"name": "Geranium ruizii", "matched_term": "Geranium dielsianum"}, "Geranium dielsianum")
    assert not imagenes._coincide({"name": "Mentha piperita"}, "Mentha spicata")
