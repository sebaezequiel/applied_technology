"""Genera el mismo capítulo con Gemini y con Ollama para compararlos.

    python -m scripts.primera_prueba "libro.epub" --capitulo 5 [--sin-audio] [--solo gemini]
"""

import argparse
import json
import sys
import time
from pathlib import Path

from podgen import audio, config, proyecto
from podgen.capitulos import importar
from podgen.guion import generador
from podgen.proveedores.gemini import Gemini
from podgen.proveedores.ollama import Ollama


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    opciones = argparse.ArgumentParser(description=__doc__)
    opciones.add_argument("libro", type=Path)
    opciones.add_argument("--capitulo", type=int, default=1)
    opciones.add_argument("--sin-audio", action="store_true")
    opciones.add_argument("--solo", choices=["gemini", "ollama"])
    args = opciones.parse_args()

    cfg = config.cargar(Path(__file__).resolve().parent.parent)
    titulo, autor, capitulos = importar.extraer(args.libro)
    if not 1 <= args.capitulo <= len(capitulos):
        sys.exit(f"El libro tiene {len(capitulos)} capítulos.")
    print(f"{titulo} · capítulo {args.capitulo}: {capitulos[args.capitulo - 1][0]}", flush=True)

    for nombre, clase in (("gemini", Gemini), ("ollama", Ollama)):
        if args.solo and args.solo != nombre:
            continue
        proveedor = clase(cfg)
        carpeta = proyecto.crear(
            cfg.raiz_libros / f"podcast_prueba_{nombre}", titulo, autor, capitulos)
        estado = proyecto.leer(carpeta)
        for capitulo in estado["capitulos"]:
            capitulo["seleccionado"] = capitulo["numero"] == args.capitulo
        proyecto.guardar(carpeta, estado)
        inicio = time.monotonic()
        try:
            episodios = generador.generar_capitulo(carpeta, args.capitulo, proveedor)
            texto_listo = time.monotonic() - inicio
            palabras = citas = 0
            for episodio in episodios:
                guion = carpeta / "guiones" / f"{episodio}.txt"
                palabras += len(guion.read_text("utf-8").split())
                citas += len(json.loads(guion.with_suffix(".citas.json").read_text("utf-8")))
                if not args.sin_audio:
                    audio.generar(guion, carpeta / "audio" / f"{episodio}.mp3",
                                  estado["voces"], cfg.raiz_voces)
            print(f"{proveedor.nombre}: guion en {texto_listo:.0f} s, total "
                  f"{time.monotonic() - inicio:.0f} s, {palabras} palabras, {citas} citas "
                  f"verificadas\n  {carpeta}", flush=True)
        except Exception as error:
            print(f"{proveedor.nombre}: FALLÓ tras {time.monotonic() - inicio:.0f} s: {error}",
                  flush=True)


if __name__ == "__main__":
    main()
