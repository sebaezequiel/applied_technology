"""Carpeta de un libro: capítulos, portada, estado.json y ficha.md."""

import json
import os
import re
import tempfile
import unicodedata
from pathlib import Path

VOCES_PREDETERMINADAS = {"LOCUTOR_1": "en-US-AndrewMultilingualNeural",
                         "LOCUTOR_2": "en-US-BrianMultilingualNeural"}


def escribir_atomico(ruta: Path, datos: str | bytes) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(datos, str):
        datos = datos.encode("utf-8")
    descriptor, temporal = tempfile.mkstemp(dir=ruta.parent, suffix=".tmp")
    try:
        with os.fdopen(descriptor, "wb") as archivo:
            archivo.write(datos)
        os.replace(temporal, ruta)
    finally:
        Path(temporal).unlink(missing_ok=True)


def _nombre_seguro(titulo: str) -> str:
    plano = unicodedata.normalize("NFKD", titulo).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", plano.lower()).strip("_")[:80] or "libro"


def crear(raiz: Path, titulo: str, autor: str, capitulos: list[tuple[str, str]],
          portada: tuple[str, bytes] | None = None) -> Path:
    """`portada` es (extensión, contenido de la imagen)."""
    base = f"podcast_{_nombre_seguro(titulo)}"
    carpeta, n = raiz / base, 1
    while carpeta.exists():
        n += 1
        carpeta = raiz / f"{base}_{n}"
    carpeta.mkdir(parents=True)
    lista = []
    for numero, (nombre, texto) in enumerate(capitulos, start=1):
        escribir_atomico(carpeta / "capitulos" / f"cap_{numero:02d}.txt", texto)
        lista.append({
            "numero": numero, "titulo": nombre, "palabras": len(texto.split()),
            "seleccionado": True, "estado": "pendiente", "error": None,
            "modelo": None, "segundos": None, "episodios": [],
        })
    nombre_portada = None
    if portada:
        nombre_portada = f"portada{portada[0]}"
        escribir_atomico(carpeta / nombre_portada, portada[1])
    # estado.json se escribe al final: sin él, la carpeta no cuenta como libro.
    guardar(carpeta, {
        "titulo": titulo, "autor": autor, "voces": dict(VOCES_PREDETERMINADAS),
        "al_agotar": "esperar", "capitulos": lista, "portada": nombre_portada,
    })
    return carpeta


def leer(carpeta: Path) -> dict:
    return json.loads((carpeta / "estado.json").read_text("utf-8"))


def guardar(carpeta: Path, estado: dict) -> None:
    escribir_atomico(carpeta / "estado.json", json.dumps(estado, ensure_ascii=False, indent=2))


def leer_ficha(carpeta: Path) -> str:
    ruta = carpeta / "ficha.md"
    return ruta.read_text("utf-8") if ruta.exists() else ""


def actualizar_ficha(carpeta: Path, numero: int, texto: str) -> None:
    partes = re.split(r"^## cap_(\d+)\n", leer_ficha(carpeta), flags=re.M)
    secciones = {int(partes[i]): partes[i + 1].strip() for i in range(1, len(partes), 2)}
    secciones[numero] = texto.strip()
    escribir_atomico(carpeta / "ficha.md", "".join(
        f"## cap_{n:02d}\n{secciones[n]}\n\n" for n in sorted(secciones)))
