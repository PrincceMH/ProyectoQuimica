"""Proveedores de IA intercambiables: Gemini, OpenAI (ChatGPT) o SinIA."""
import json
import re

import config
from fuentes import http


class ErrorIA(Exception):
    """Error de la IA con un mensaje claro para mostrar en pantalla."""


class LimiteIA(ErrorIA):
    """Error 429: se superó el límite gratuito de consultas."""


def extraer_json(texto: str) -> dict:
    if not texto:
        raise ErrorIA("La IA devolvió una respuesta vacía.")
    t = texto.strip()
    bloque = re.search(r"```(?:json)?\s*(.*?)```", t, re.DOTALL | re.IGNORECASE)
    if bloque:
        t = bloque.group(1).strip()
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    i, j = t.find("{"), t.rfind("}")
    if i != -1 and j > i:
        try:
            return json.loads(t[i : j + 1])
        except json.JSONDecodeError:
            pass
    raise ErrorIA("La IA no devolvió un JSON válido.")


class ProveedorBase:
    nombre = "Base"
    modelo = ""
    modelo_real = ""  # el modelo que respondió de verdad (puede ser uno de respaldo)
    avisos: list[str] = []  # modelos que fallaron antes de obtener respuesta
    disponible = False

    def generar_json(self, instrucciones: str, contenido: str) -> dict:
        raise NotImplementedError

    def descripcion(self) -> str:
        return f"{self.nombre} · {self.modelo}" if self.modelo else self.nombre


class SinIA(ProveedorBase):

    nombre = "Sin IA"

    def generar_json(self, instrucciones: str, contenido: str) -> dict:
        raise ErrorIA("Sin clave de API: se muestran solo los datos de las fuentes.")


class Gemini(ProveedorBase):
    nombre = "Gemini"
    ESPERA = 75  # segundos máximos por modelo antes de pasar al de respaldo
    URL = "https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"

    def __init__(self, api_key: str, modelo: str, respaldo: list[str] | None = None):
        self.api_key = api_key
        self.modelo = modelo
        self.modelos = [modelo] + [m for m in (respaldo or []) if m != modelo]
        self.disponible = True

    def generar_json(self, instrucciones: str, contenido: str) -> dict:
        cuerpo = {
            "systemInstruction": {"parts": [{"text": instrucciones}]},
            "contents": [{"role": "user", "parts": [{"text": contenido}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
        }
        ultimo = None
        self.avisos = []  # por qué se saltó cada modelo (para mostrarlo y explicarlo)
        # Si el modelo principal no existe (404), está saturado (503) o llegó a su límite (429),
        # probamos los de respaldo (cada modelo tiene su propio límite gratuito)
        for modelo in self.modelos:
            try:
                r = http.post_json(self.URL.format(modelo=modelo), cuerpo,
                                   headers={"x-goog-api-key": self.api_key}, timeout=self.ESPERA)
            except http.ErrorFuente as e:
                # Sin respuesta (tiempo agotado o red caída): se prueba el modelo de respaldo
                self.avisos.append(f"{modelo}: sin respuesta en {self.ESPERA} s")
                ultimo = ErrorIA(f"Gemini no respondió a tiempo ({e}).")
                continue
            if r.status_code == 200:
                self.modelo = modelo
                datos = r.json()
                # Gemini informa en 'modelVersion' qué modelo respondió realmente
                self.modelo_real = datos.get("modelVersion") or modelo
                try:
                    partes = datos["candidates"][0]["content"]["parts"]
                except (KeyError, IndexError):
                    motivo = datos.get("promptFeedback", {}).get("blockReason") or \
                        (datos.get("candidates") or [{}])[0].get("finishReason", "desconocido")
                    raise ErrorIA(f"Gemini no generó respuesta (motivo: {motivo}).")
                texto = "".join(p.get("text", "") for p in partes if not p.get("thought"))
                return extraer_json(texto)
            self.avisos.append(f"{modelo}: HTTP {r.status_code}")
            if r.status_code == 429:
                ultimo = LimiteIA(
                    "Se alcanzó el límite gratuito de Gemini (error 429). Espera un minuto y "
                    "vuelve a intentar, o usa un modelo 'flash-lite'.")
                continue
            if r.status_code in (400, 401, 403) and "API key" in r.text:
                raise ErrorIA("La GEMINI_API_KEY no es válida. Revisa el archivo .env.")
            ultimo = ErrorIA(f"Gemini respondió HTTP {r.status_code} con el modelo {modelo}: "
                             f"{r.text[:200]}")
        raise ultimo or ErrorIA("Gemini no respondió.")


class OpenAI(ProveedorBase):
    nombre = "OpenAI"
    URL = "https://api.openai.com/v1/responses"

    def __init__(self, api_key: str, modelo: str):
        self.api_key = api_key
        self.modelo = modelo
        self.disponible = True

    def generar_json(self, instrucciones: str, contenido: str) -> dict:
        cuerpo = {
            "model": self.modelo,
            "instructions": instrucciones,
            "input": contenido + "\n\nResponde únicamente con un objeto JSON.",
            "text": {"format": {"type": "json_object"}},
        }
        r = http.post_json(self.URL, cuerpo, headers={"Authorization": f"Bearer {self.api_key}"})
        if r.status_code == 429:
            raise LimiteIA("Se alcanzó el límite de OpenAI (error 429). Revisa tu saldo o espera un momento.")
        if r.status_code == 401:
            raise ErrorIA("La OPENAI_API_KEY no es válida. Revisa el archivo .env.")
        if r.status_code != 200:
            raise ErrorIA(f"OpenAI respondió HTTP {r.status_code}: {r.text[:200]}")
        datos = r.json()
        self.modelo_real = datos.get("model") or self.modelo
        texto = datos.get("output_text") or "".join(
            c.get("text", "")
            for item in datos.get("output", []) if item.get("type") == "message"
            for c in item.get("content", []) if c.get("type") == "output_text")
        return extraer_json(texto)


# Selección del proveedor de IA (Gemini, OpenAI o sin IA) según el .env
def obtener_proveedor() -> ProveedorBase:
    a = config.ajustes()
    if a["IA_PROVEEDOR"] == "openai" and a["OPENAI_API_KEY"]:
        return OpenAI(a["OPENAI_API_KEY"], a["OPENAI_MODELO"])
    if a["IA_PROVEEDOR"] == "gemini" and a["GEMINI_API_KEY"]:
        return Gemini(a["GEMINI_API_KEY"], a["GEMINI_MODELO"], a["GEMINI_MODELOS_RESPALDO"])
    return SinIA()
