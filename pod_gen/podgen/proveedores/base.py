from typing import Protocol


class ErrorProveedor(Exception):
    """Fallo que no se arregla esperando; el mensaje es para la persona."""


class RespuestaCortada(ErrorProveedor):
    """El modelo recortó la entrada o la salida."""


class CupoAgotado(Exception):
    """Conviene reintentar más tarde (cupo, servicio saturado o sin red)."""

    def __init__(self, mensaje: str = "Cupo agotado", reintentar_en: int = 900):
        super().__init__(mensaje)
        self.reintentar_en = reintentar_en


class Proveedor(Protocol):
    nombre: str
    max_caracteres: int

    def generar(self, instrucciones: str, texto: str, esquema: dict | None = None) -> str: ...
