"""Configuración común de las pruebas.

Las pruebas NO usan internet: un fixture automático bloquea toda petición HTTP y cualquier
prueba que intente salir a la red falla. Las respuestas de las APIs se simulan con
monkeypatch y con los archivos de tests/datos (resultados reales guardados antes).
"""
import json
from pathlib import Path

import pytest
import requests

DATOS = Path(__file__).parent / "datos"


@pytest.fixture(autouse=True)
def sin_internet(monkeypatch):
    def bloqueado(*args, **kwargs):
        raise AssertionError(f"La prueba intentó usar internet: {args[:2]}")
    for nombre in ("request", "get", "post"):
        monkeypatch.setattr(requests, nombre, bloqueado)
    monkeypatch.setattr(requests.Session, "request", bloqueado)


@pytest.fixture
def ficha_muna() -> dict:
    return json.loads((DATOS / "ficha_muna.json").read_text(encoding="utf-8"))


@pytest.fixture
def ficha_hercampuri() -> dict:
    """Planta con pocos datos (1 paper, 2 compuestos): debe llevar «Datos limitados»."""
    return json.loads((DATOS / "ficha_hercampuri.json").read_text(encoding="utf-8"))


@pytest.fixture
def enfermedad_faringitis() -> dict:
    return json.loads((DATOS / "enfermedad_faringitis.json").read_text(encoding="utf-8"))


class RespuestaFalsa:
    """Imita a requests.Response para simular a Gemini."""
    def __init__(self, codigo: int = 200, datos: dict | None = None, texto: str = ""):
        self.status_code, self._datos, self.text = codigo, datos or {}, texto

    def json(self):
        return self._datos


def respuesta_gemini(contenido: dict, modelo: str = "gemini-3.6-flash") -> RespuestaFalsa:
    return RespuestaFalsa(200, {"modelVersion": modelo, "candidates": [
        {"content": {"parts": [{"text": json.dumps(contenido)}]}}]})
