"""Funciones HTTP comunes: reintentos, tiempo límite y User-Agent identificable."""
import re
import time

import requests

USER_AGENT = "PlantasMedicinalesPeru/1.0 (proyecto educativo universitario; python-requests)"
TIEMPO_LIMITE = 30
REINTENTOS = 3


class ErrorFuente(Exception):
    """Error al consultar una fuente externa (se muestra como aviso, no rompe la ficha).

    `codigo` guarda el estado HTTP (401, 403, 429...) o None si fue un fallo de red o tiempo límite.
    """

    def __init__(self, mensaje: str, codigo: int | None = None):
        super().__init__(mensaje)
        self.codigo = codigo


# Conexión común a todas las APIs, con reintentos y manejo de errores
def _pedir(metodo: str, url: str, **kwargs) -> requests.Response:
    cabeceras = {"User-Agent": USER_AGENT, **kwargs.pop("headers", {})}
    ultimo_error = None
    for intento in range(REINTENTOS):
        try:
            r = requests.request(metodo, url, headers=cabeceras, timeout=TIEMPO_LIMITE, **kwargs)
            if r.status_code == 429 or r.status_code >= 500:
                ultimo_error = ErrorFuente(f"HTTP {r.status_code} en {url}", r.status_code)
                _esperar_antes_de_reintentar(intento)
                continue
            if r.status_code == 404:
                raise ErrorFuente(f"No encontrado (404): {url}", 404)
            if r.status_code in (401, 403):  # clave inválida o sin permiso: reintentar no sirve
                raise ErrorFuente(f"Acceso denegado (HTTP {r.status_code})", r.status_code)
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            # Nunca mostrar claves: se ocultan si la URL del error las lleva como parámetro
            ultimo_error = ErrorFuente("Error de red: " + re.sub(r"(?i)(api_?key=)[^&\s)]+", r"\1***", str(e)))
            _esperar_antes_de_reintentar(intento)
    raise ultimo_error or ErrorFuente(f"Fallo desconocido en {url}")


def _esperar_antes_de_reintentar(intento: int) -> None:
    # Espera exponencial (1 s, 2 s…) solo si queda otro intento: tras el último no sirve de nada
    if intento < REINTENTOS - 1:
        time.sleep(2**intento)


def pedir(metodo: str, url: str, **kwargs) -> requests.Response:
    # Respuesta completa (para leer cabeceras como X-RateLimit-Remaining)
    return _pedir(metodo, url, **kwargs)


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
