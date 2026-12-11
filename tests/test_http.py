"""Reintentos de fuentes/http.py: espera exponencial solo cuando queda otro intento."""
import pytest
import requests

from fuentes import http


class Respuesta:
    def __init__(self, estado: int, datos: dict | None = None):
        self.status_code = estado
        self._datos = datos or {}

    def json(self):
        return self._datos

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


@pytest.fixture
def esperas(monkeypatch):
    registro = []
    monkeypatch.setattr(http.time, "sleep", registro.append)
    return registro


def test_red_caida_no_espera_tras_el_ultimo_intento(monkeypatch, esperas):
    def caida(*a, **k):
        raise requests.ConnectionError("red caída")
    monkeypatch.setattr(requests, "request", caida)
    with pytest.raises(http.ErrorFuente, match="Error de red"):
        http.get_json("https://ejemplo.org/api")
    assert esperas == [1, 2]


def test_servidor_saturado_no_espera_tras_el_ultimo_intento(monkeypatch, esperas):
    monkeypatch.setattr(requests, "request", lambda *a, **k: Respuesta(503))
    with pytest.raises(http.ErrorFuente) as e:
        http.get_json("https://ejemplo.org/api")
    assert e.value.codigo == 503
    assert esperas == [1, 2]


def test_reintenta_tras_429_y_devuelve_la_respuesta(monkeypatch, esperas):
    respuestas = iter([Respuesta(429), Respuesta(200, {"ok": True})])
    monkeypatch.setattr(requests, "request", lambda *a, **k: next(respuestas))
    assert http.get_json("https://ejemplo.org/api") == {"ok": True}
    assert esperas == [1]
