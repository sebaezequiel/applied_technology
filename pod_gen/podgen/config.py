import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values


@dataclass(frozen=True)
class Config:
    gemini_api_key: str = field(repr=False)
    gemini_model: str
    ollama_model: str
    ollama_url: str
    ollama_num_ctx: int
    raiz_libros: Path
    raiz_voces: Path


def cargar(raiz: Path) -> Config:
    archivo = dotenv_values(raiz / ".env", encoding="utf-8-sig")

    def valor(nombre: str, defecto: str = "") -> str:
        return (archivo.get(nombre) or os.environ.get(nombre) or defecto).strip()

    return Config(
        gemini_api_key=valor("GEMINI_API_KEY"),
        gemini_model=valor("GEMINI_MODEL", "gemini-3.8-flash"),
        ollama_model=valor("OLLAMA_MODEL", "qwen2.5:7b"),
        ollama_url=valor("OLLAMA_URL", "http://127.0.0.1:11434"),
        ollama_num_ctx=int(valor("OLLAMA_NUM_CTX", "8192")),
        raiz_libros=raiz,
        raiz_voces=raiz / "voces",
    )
