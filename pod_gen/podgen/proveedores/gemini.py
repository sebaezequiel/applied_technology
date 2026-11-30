import re

import httpx
from google import genai
from google.genai import errors, types

from podgen.proveedores.base import CupoAgotado, ErrorProveedor, RespuestaCortada

try:  # google-genai 3 usa httpx2
    import httpx2

    ERRORES_DE_RED = (httpx.TransportError, httpx2.TransportError)
except ImportError:  # pragma: no cover
    ERRORES_DE_RED = (httpx.TransportError,)


TIEMPO_LIMITE_MS = 300_000
# Un cupo de cero no se recupera esperando.
SIN_CUPO = re.compile(r"limit:\s*0\b|quotaValue['\"]?\s*:\s*['\"]0['\"]")


def _retraso(error: errors.APIError) -> int:
    sugerido = re.search(r"retryDelay['\"]?\s*:\s*['\"](\d+)", str(error.details))
    return max(int(sugerido.group(1)), 5) if sugerido else 900


class Gemini:
    max_caracteres = 100_000

    def __init__(self, cfg, cliente=None):
        self.cfg = cfg
        self.cliente = cliente
        self.nombre = f"gemini:{cfg.gemini_model}"

    def generar(self, instrucciones: str, texto: str, esquema: dict | None = None) -> str:
        if self.cliente is None:
            if not self.cfg.gemini_api_key:
                raise ErrorProveedor("Falta GEMINI_API_KEY en el archivo .env.")
            # Sin límite, una conexión colgada bloquearía la cola para siempre.
            self.cliente = genai.Client(
                api_key=self.cfg.gemini_api_key,
                http_options=types.HttpOptions(timeout=TIEMPO_LIMITE_MS))
        conf = {"system_instruction": instrucciones}
        if esquema:
            conf |= {"response_mime_type": "application/json", "response_json_schema": esquema}
        try:
            respuesta = self.cliente.models.generate_content(
                model=self.cfg.gemini_model, contents=texto, config=conf)
        except errors.APIError as error:
            if error.code == 429 and SIN_CUPO.search(f"{error.details} {error.message}"):
                raise ErrorProveedor(
                    f"El modelo '{self.cfg.gemini_model}' no tiene cupo gratuito. "
                    "Elegí otro en GEMINI_MODEL dentro de .env.") from None
            if error.code in (429, 500, 502, 503, 504):
                raise CupoAgotado(f"Gemini no disponible ({error.code})", _retraso(error)) from None
            detalle = str(error.message or "")
            if self.cfg.gemini_api_key:
                detalle = detalle.replace(self.cfg.gemini_api_key, "***")
            raise ErrorProveedor(
                f"Gemini rechazó el pedido ({error.code}). Revisá la clave y el modelo "
                f"'{self.cfg.gemini_model}'. {detalle}") from None
        except ERRORES_DE_RED as error:
            raise CupoAgotado("Sin conexión con Gemini", 60) from error
        candidatos = respuesta.candidates or []
        if candidatos and "MAX_TOKENS" in str(candidatos[0].finish_reason):
            raise RespuestaCortada("Gemini cortó la respuesta por longitud.")
        if not respuesta.text:
            raise ErrorProveedor("Gemini devolvió una respuesta vacía.")
        return respuesta.text
