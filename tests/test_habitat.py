"""Hábitat y distribución: ubicación de registros, presencia documentada/estimada y caché antigua."""
import json

import pytest

import config
from fuentes import http
from fuentes import taxonomia as t
from servicios import informe_pdf


@pytest.mark.parametrize("lat, lon, esperado", [
    (-12.046, -77.043, "Lima"), (-13.53, -71.97, "Cusco"), (-3.75, -73.25, "Loreto"),
    (-16.4, -71.53, "Arequipa"), (0.0, 0.0, None)])
def test_departamento_por_coordenadas(lat, lon, esperado):
    assert t.departamento_por_coordenadas(lat, lon) == esperado


def test_registro_con_precision_parcial_no_inventa_campos():
    p = t.punto_registro({"decimalLatitude": -13.5312, "decimalLongitude": -71.9671, "key": 7,
                          "county": "Urubamba", "basisOfRecord": "PRESERVED_SPECIMEN"})
    assert p["departamento"] == "Cusco" and p["estimados"] == ["departamento"]
    assert p["provincia"] == "Urubamba" and p["distrito"] == "" and p["localidad"] == ""
    assert p["altitud_m"] is None and p["habitat"] == "" and p["incertidumbre_m"] is None
    assert p["tipo_registro"] == "Espécimen de herbario"


def test_registro_completo_usa_los_campos_del_registro():
    p = t.punto_registro({"decimalLatitude": -11.3406, "decimalLongitude": -76.4122, "stateProvince": "Junín",
                          "county": "Jauja", "municipality": "Apata", "verbatimLocality": "Apata, Jauja, PE",
                          "elevation": 3350.4, "elevationAccuracy": 10, "habitat": " Pajonal ",
                          "coordinateUncertaintyInMeters": 25, "basisOfRecord": "HUMAN_OBSERVATION"})
    assert (p["departamento"], p["provincia"], p["distrito"]) == ("Junín", "Jauja", "Apata")
    assert p["estimados"] == [] and p["localidad"] == "Apata, Jauja, PE"
    assert (p["altitud_m"], p["precision_altitud_m"], p["habitat"]) == (3350, 10, "Pajonal")
    assert p["presencia"] == t.DOCUMENTADA


def test_registro_sin_coordenadas_se_descarta():
    assert t.punto_registro({"stateProvince": "Cusco"}) is None


def test_urls_de_mapas():
    assert t.url_google_maps(-12.05, -77.04) == "https://www.google.com/maps/search/?api=1&query=-12.05,-77.04"
    assert "mlat=-12.05&mlon=-77.04" in t.url_openstreetmap(-12.05, -77.04)


@pytest.mark.parametrize("punto, esperado", [
    ({"lat": -12.0461, "lon": -77.0428, "base_registro": "PRESERVED_SPECIMEN"}, t.DOCUMENTADA),
    ({"lat": -12.0461, "lon": -77.0428, "base_registro": "HUMAN_OBSERVATION", "incertidumbre_m": 25000},
     t.ESTIMADA),
    ({"lat": -12.0, "lon": -77.0, "base_registro": "PRESERVED_SPECIMEN"}, t.ESTIMADA),
    ({"lat": -12.0461, "lon": -77.0428, "base_registro": "LIVING_SPECIMEN"}, t.ESTIMADA),
    ({"lat": -12.0461, "lon": -77.0428}, t.DOCUMENTADA),
])
def test_clasificacion_documentada_o_estimada(punto, esperado):
    assert t.clasificar_presencia(punto)[0] == esperado


def test_fichas_antiguas_en_cache_se_normalizan():
    for ruta in sorted((config.RAIZ / "cache" / "fichas").glob("*.json")):
        f = json.loads(ruta.read_text(encoding="utf-8"))
        for p in (f.get("habitat") or {}).get("puntos") or []:
            q = t.normalizar_punto(p)
            assert q["presencia"] in (t.DOCUMENTADA, t.ESTIMADA)
            assert q["tipo_registro"] and q["distrito"] == q["distrito"].strip()
            assert q["altitud_m"] is None or isinstance(q["altitud_m"], int)


def test_punto_antiguo_minimo():
    q = t.normalizar_punto({"lat": -13.5312, "lon": -71.9671, "departamento": "Cusco"})
    assert q["provincia"] == "" and q["tipo_registro"] == t.NO_REPORTADO and q["estimados"] == []


def test_pdf_incluye_tabla_de_localidades(ficha_muna, monkeypatch):
    def caido(*a, **k):
        raise http.ErrorFuente("sin red")
    monkeypatch.setattr(http, "get_bytes", caido)
    ficha_muna["habitat"]["puntos"] = [
        {"lat": -13.5312, "lon": -71.9671, "clave": 9, "base_registro": "PRESERVED_SPECIMEN", "provincia": "Cusco"},
        {"lat": -12.0, "lon": -77.0}]
    tablas = []
    original = informe_pdf.Informe.tabla
    monkeypatch.setattr(informe_pdf.Informe, "tabla",
                        lambda self, filas, *a, **k: (tablas.append(filas), original(self, filas, *a, **k)))
    assert informe_pdf.generar_pdf(ficha_muna)[:5] == b"%PDF-"
    loc = next(f for f in tablas if f[0][0].startswith("Ubicación"))
    assert loc[1][:2] == ["Cusco (est.) / Cusco", "-13.5312, -71.9671"]
    assert loc[1][3:] == ["Espécimen de herbario", "documentada", "[GBIF](https://www.gbif.org/occurrence/9)"]
    assert loc[2][2] == "No reportado" and loc[2][4] == "estimada"
