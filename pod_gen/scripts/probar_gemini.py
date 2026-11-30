"""Prueba real y mínima de la conexión con Gemini."""

import sys
from pathlib import Path

from podgen import config
from podgen.proveedores.gemini import Gemini

sys.stdout.reconfigure(encoding="utf-8")
proveedor = Gemini(config.cargar(Path(__file__).resolve().parent.parent))
print(proveedor.nombre)
print(proveedor.generar("Responde en español, en pocas palabras.", "Responde solo: hola"))
