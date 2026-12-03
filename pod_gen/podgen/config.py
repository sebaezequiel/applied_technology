"""Configuración. El código y el .env viven en pod_gen; los libros, voces, clave y registro,
en una carpeta de datos aparte (por defecto C:\\pod_gen-data, como C:\\audix-data).

Para usar otra carpeta, definí POD_GEN_DATA_DIR en el .env o en el entorno.
"""

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

DATOS_PREDETERMINADOS = Path(r"C:\pod_gen-data")
# Lo que antes se guardaba junto al código y ahora va a la carpeta de datos.
A_MIGRAR = ("podcast_*", "voces", "_seguridad", "_registro")


@dataclass(frozen=True)
class Config:
    experiential_api_key: str = field(repr=False)
    deepseek_model: str
    gpt_model: str
    gemini_api_key: str = field(repr=False)
    gemini_model: str
    ollama_model: str
    ollama_url: str
    ollama_num_ctx: int
    raiz_libros: Path
    raiz_voces: Path


def _lector(raiz: Path):
    archivo = dotenv_values(raiz / ".env", encoding="utf-8-sig")

    def valor(nombre: str, defecto: str = "") -> str:
        return (archivo.get(nombre) or os.environ.get(nombre) or defecto).strip()

    return valor


def carpeta_de_datos(raiz: Path) -> Path:
    return Path(_lector(raiz)("POD_GEN_DATA_DIR") or DATOS_PREDETERMINADOS)


def cargar(raiz: Path) -> Config:
    valor = _lector(raiz)
    datos = carpeta_de_datos(raiz)
    return Config(
        experiential_api_key=valor("EXPERIENTIAL_API_KEY"),
        deepseek_model=valor("DEEPSEEK_MODEL", "deepseek-v4.1-flash:free"),
        gpt_model=valor("GPT_MODEL", "gpt-6-luna:free"),
        gemini_api_key=valor("GEMINI_API_KEY"),
        gemini_model=valor("GEMINI_MODEL", "gemini-3.8-flash"),
        ollama_model=valor("OLLAMA_MODEL", "qwen2.5:7b"),
        ollama_url=valor("OLLAMA_URL", "http://127.0.0.1:11434"),
        ollama_num_ctx=int(valor("OLLAMA_NUM_CTX", "8192")),
        raiz_libros=datos,
        raiz_voces=datos / "voces",
    )


def migrar(raiz: Path, datos: Path) -> list[str]:
    """Mueve a `datos` lo que haya quedado junto al código. No pisa nada: lo que ya exista en
    destino se deja donde está. Devuelve los nombres movidos."""
    if raiz.resolve() == datos.resolve():
        return []
    datos.mkdir(parents=True, exist_ok=True)
    movidos = []
    for patron in A_MIGRAR:
        for origen in sorted(raiz.glob(patron)):
            destino = datos / origen.name
            if origen.is_dir() and not destino.exists():
                shutil.move(str(origen), str(destino))
                movidos.append(origen.name)
    return movidos
