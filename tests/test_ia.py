"""La IA nunca es la fuente: verificación de PMID, respaldo entre modelos y modo SinIA."""
import pytest

import config
from fuentes import http
from ia import proveedores
from ia.proveedores import ErrorIA, Gemini, SinIA, extraer_json
from servicios.ficha import verificar_respuesta_ia
from tests.conftest import RespuestaFalsa, respuesta_gemini


def test_pmid_inventado_se_descarta():
    respuesta = {"propiedades": [
        {"propiedad": "Antioxidante", "descripcion": "x", "pmids": ["11111111"]},
        {"propiedad": "Inventada", "descripcion": "y", "pmids": ["99999999"]},
        {"propiedad": "Sin cita", "descripcion": "z", "pmids": []}]}
    limpia, descartadas = verificar_respuesta_ia(respuesta, ["11111111"])
    assert [p["propiedad"] for p in limpia["propiedades"]] == ["Antioxidante"]
    assert {d["texto"] for d in descartadas} == {"Inventada", "Sin cita"}
    assert any("99999999" in d["motivo"] for d in descartadas)


def test_pmid_con_formato_raro_se_normaliza():
    limpia, descartadas = verificar_respuesta_ia(
        {"ranking": [{"planta": "A", "justificacion": "j", "pmids": ["PMID: 11111111"]}]}, ["11111111"])
    assert limpia["ranking"][0]["pmids"] == ["11111111"] and not descartadas


def test_en_listas_opcionales_se_quita_solo_el_pmid_falso():
    limpia, _ = verificar_respuesta_ia(
        {"precauciones": [{"texto": "t", "pmids": ["11111111", "22222222"]}]}, ["11111111"])
    assert limpia["precauciones"][0]["pmids"] == ["11111111"]


@pytest.mark.parametrize("texto", ['{"a": 1}', '```json\n{"a": 1}\n```', 'Claro: {"a": 1} listo'])
def test_extraer_json_acepta_varios_formatos(texto):
    assert extraer_json(texto) == {"a": 1}


def test_extraer_json_invalido():
    with pytest.raises(ErrorIA):
        extraer_json("no es json")
    with pytest.raises(ErrorIA):
        extraer_json("")


def test_gemini_usa_respaldo_si_el_principal_esta_saturado(monkeypatch):
    llamadas = []

    def falso(url, cuerpo, headers=None, timeout=120):
        llamadas.append(url)
        if "gemini-3.6-flash:" in url:
            return RespuestaFalsa(503, texto="overloaded")
        return respuesta_gemini({"resumen": "ok"}, "gemini-3.5-flash-lite")

    monkeypatch.setattr(http, "post_json", falso)
    g = Gemini("clave-falsa", "gemini-3.6-flash", ["gemini-3.5-flash-lite"])
    assert g.generar_json("i", "c") == {"resumen": "ok"}
    assert g.modelo_real == "gemini-3.5-flash-lite"
    assert g.avisos == ["gemini-3.6-flash: HTTP 503"]
    assert len(llamadas) == 2


def test_gemini_sin_respuesta_a_tiempo_pasa_al_respaldo(monkeypatch):
    def falso(url, cuerpo, headers=None, timeout=120):
        if "gemini-3.6-flash:" in url:
            raise http.ErrorFuente("tiempo agotado")
        return respuesta_gemini({"ok": True}, "gemini-3.5-flash-lite")

    monkeypatch.setattr(http, "post_json", falso)
    g = Gemini("clave-falsa", "gemini-3.6-flash", ["gemini-3.5-flash-lite"])
    assert g.generar_json("i", "c") == {"ok": True}
    assert "sin respuesta" in g.avisos[0]


def test_gemini_todos_los_modelos_fallan(monkeypatch):
    monkeypatch.setattr(http, "post_json", lambda *a, **k: RespuestaFalsa(429, texto="cuota"))
    g = Gemini("clave-falsa", "m1", ["m2"])
    with pytest.raises(ErrorIA) as e:
        g.generar_json("i", "c")
    assert "429" in str(e.value)


def test_sin_clave_el_proveedor_es_sinia(monkeypatch):
    monkeypatch.setattr(config, "ajustes", lambda: {"IA_PROVEEDOR": "gemini", "GEMINI_API_KEY": ""})
    p = proveedores.obtener_proveedor()
    assert isinstance(p, SinIA) and not p.disponible


def test_cambio_de_proveedor_con_el_env(monkeypatch):
    base = {"GEMINI_API_KEY": "g", "GEMINI_MODELO": "m", "GEMINI_MODELOS_RESPALDO": [],
            "OPENAI_API_KEY": "o", "OPENAI_MODELO": "gpt"}
    monkeypatch.setattr(config, "ajustes", lambda: {**base, "IA_PROVEEDOR": "openai"})
    assert proveedores.obtener_proveedor().nombre == "OpenAI"
    monkeypatch.setattr(config, "ajustes", lambda: {**base, "IA_PROVEEDOR": "gemini"})
    assert proveedores.obtener_proveedor().nombre == "Gemini"
