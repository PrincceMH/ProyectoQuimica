"""Funciones HTTP comunes: reintentos, tiempo límite y User-Agent identificable."""
import time

import requests

USER_AGENT = "PlantasMedicinalesPeru/1.0 (proyecto educativo universitario; python-requests)"
TIEMPO_LIMITE = 30
REINTENTOS = 3


class ErrorFuente(Exception):
    """Error al consultar una fuente externa (se muestra como aviso, no rompe la ficha)."""


# Conexión común a todas las APIs, con reintentos y manejo de errores
def _pedir(metodo: str, url: str, **kwargs) -> requests.Response:
    cabeceras = {"User-Agent": USER_AGENT, **kwargs.pop("headers", {})}
    ultimo_error = None
    for intento in range(REINTENTOS):
        try:
            r = requests.request(metodo, url, headers=cabeceras, timeout=TIEMPO_LIMITE, **kwargs)
            if r.status_code == 429 or r.status_code >= 500:
                ultimo_error = ErrorFuente(f"HTTP {r.status_code} en {url}")
                time.sleep(2**intento)
                continue
            if r.status_code == 404:
                raise ErrorFuente(f"No encontrado (404): {url}")
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            ultimo_error = ErrorFuente(f"Error de red: {e}")
            time.sleep(2**intento)
    raise ultimo_error or ErrorFuente(f"Fallo desconocido en {url}")


def get_json(url: str, params: dict | None = None, headers: dict | None = None) -> dict:
    return _pedir("GET", url, params=params, headers=headers or {}).json()


def get_text(url: str, params: dict | None = None, headers: dict | None = None) -> str:
    r = _pedir("GET", url, params=params, headers=headers or {})
    r.encoding = r.encoding or "utf-8"
    return r.text


def get_bytes(url: str, params: dict | None = None) -> bytes:
    return _pedir("GET", url, params=params).content


def post_json(url: str, cuerpo: dict, headers: dict | None = None, timeout: int = 120) -> requests.Response:
    cabeceras = {"User-Agent": USER_AGENT, "Content-Type": "application/json", **(headers or {})}
    try:
        return requests.post(url, json=cuerpo, headers=cabeceras, timeout=timeout)
    except requests.RequestException as e:
        raise ErrorFuente(f"Error de red: {e}") from e


def put_json(url: str, cuerpo: dict, headers: dict | None = None) -> dict:
    return _pedir("PUT", url, json=cuerpo, headers=headers or {}).json()
