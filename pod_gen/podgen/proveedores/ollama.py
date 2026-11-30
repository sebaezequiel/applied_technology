import httpx

from podgen.proveedores.base import ErrorProveedor, RespuestaCortada


class Ollama:
    max_caracteres = 12_000

    def __init__(self, cfg, http: httpx.Client | None = None):
        self.cfg = cfg
        self.nombre = f"ollama:{cfg.ollama_model}"
        # En CPU una respuesta puede tardar muchos minutos: sin límite de lectura.
        self.http = http or httpx.Client(
            base_url=cfg.ollama_url, timeout=httpx.Timeout(None, connect=10))

    def generar(self, instrucciones: str, texto: str, esquema: dict | None = None) -> str:
        pedido = {
            "model": self.cfg.ollama_model,
            "messages": [
                {"role": "system", "content": instrucciones},
                {"role": "user", "content": texto},
            ],
            "stream": False,
            "options": {"num_ctx": self.cfg.ollama_num_ctx},
        }
        if esquema:
            pedido["format"] = esquema
        try:
            respuesta = self.http.post("/api/chat", json=pedido)
        except httpx.HTTPError as error:
            raise ErrorProveedor("No se pudo conectar con Ollama. ¿Está abierto?") from error
        if respuesta.status_code == 404:
            raise ErrorProveedor(
                f"Ollama no tiene el modelo. Ejecutá: ollama pull {self.cfg.ollama_model}")
        if respuesta.status_code != 200:
            raise ErrorProveedor(f"Ollama falló ({respuesta.status_code}): {respuesta.text[:200]}")
        datos = respuesta.json()
        if (datos.get("done_reason") == "length"
                or datos.get("prompt_eval_count", 0) >= self.cfg.ollama_num_ctx - 16):
            raise RespuestaCortada("Ollama recortó el texto: no entra en su contexto.")
        return datos["message"]["content"]
