"""Modelos de Experiential (API compatible con OpenAI): DeepSeek y GPT Luna."""

import httpx

from podgen.proveedores.base import CupoAgotado, ErrorProveedor, RespuestaCortada

URL = "https://api.experientiallabs.ai/v1"
TIEMPO_LIMITE = 300  # segundos; sin límite, una conexión colgada bloquearía la cola
MAXIMO_DE_SALIDA = 32_000  # incluye lo que el modelo gasta razonando antes de contestar
# 429 que se pasan en segundos; el resto (cupo diario o créditos) no conviene esperarlos.
LIMITES_POR_MINUTO = {"rate_limit_exceeded", "admission_capacity_exceeded"}


def _cuerpo(respuesta: httpx.Response) -> dict:
    try:
        datos = respuesta.json()
    except ValueError:
        return {}
    return datos if isinstance(datos, dict) else {}


def _espera(respuesta: httpx.Response, defecto: int) -> int:
    pedida = respuesta.headers.get("retry-after", "")
    return max(int(pedida), 5) if pedida.isdigit() else defecto


class Experiential:
    max_caracteres = 100_000

    def __init__(self, cfg, modelo: str, http: httpx.Client | None = None):
        self.cfg, self.modelo = cfg, modelo
        self.nombre = f"experiential:{modelo}"
        self.http = http or httpx.Client(base_url=URL, timeout=TIEMPO_LIMITE)

    def generar(self, instrucciones: str, texto: str, esquema: dict | None = None) -> str:
        if not self.cfg.experiential_api_key:
            raise ErrorProveedor("Falta EXPERIENTIAL_API_KEY en el archivo .env.")
        pedido = {
            "model": self.modelo,
            "messages": [
                {"role": "system", "content": instrucciones},
                {"role": "user", "content": texto},
            ],
            "max_tokens": MAXIMO_DE_SALIDA,
        }
        if esquema:
            pedido["response_format"] = {
                "type": "json_schema", "json_schema": {"name": "respuesta", "schema": esquema}}
        try:
            respuesta = self.http.post(
                "/chat/completions", json=pedido,
                headers={"Authorization": f"Bearer {self.cfg.experiential_api_key}"})
        except httpx.HTTPError as error:
            raise CupoAgotado(f"Sin conexión con {self.modelo}", 60) from error
        if respuesta.status_code != 200:
            raise self._error(respuesta)
        try:
            eleccion = _cuerpo(respuesta)["choices"][0]
            contenido, fin = eleccion["message"]["content"], eleccion.get("finish_reason")
        except (KeyError, IndexError, TypeError):
            contenido = fin = None
        if fin == "length":
            raise RespuestaCortada(f"{self.modelo} cortó la respuesta por longitud.")
        if not contenido:
            raise ErrorProveedor(f"{self.modelo} devolvió una respuesta vacía.")
        return contenido

    def _error(self, respuesta: httpx.Response) -> Exception:
        detalle = _cuerpo(respuesta).get("error")
        detalle = detalle if isinstance(detalle, dict) else {}
        codigo = str(detalle.get("code") or "")
        estado = respuesta.status_code
        no_disponible = f"{self.modelo} no disponible ({estado} {codigo})".replace(" )", ")")
        if estado == 429:
            defecto = 60 if codigo in LIMITES_POR_MINUTO else 900
            return CupoAgotado(no_disponible, _espera(respuesta, defecto))
        if estado >= 500:
            return CupoAgotado(no_disponible, _espera(respuesta, 30))
        mensaje = str(detalle.get("message") or "").replace(self.cfg.experiential_api_key, "***")
        return ErrorProveedor(
            f"Experiential rechazó el pedido ({estado} {codigo}). Revisá la clave y el modelo "
            f"'{self.modelo}'. {mensaje}")
