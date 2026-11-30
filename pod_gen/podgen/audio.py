"""Guion -> MP3 con Piper: una voz por locutor."""

import subprocess
import sys
from pathlib import Path

import lameenc
import numpy as np

from podgen import proyecto
from podgen.guion import formato

FRECUENCIA = 22050
SILENCIO_SEGUNDOS = 0.35

VOCES = [
    "es_AR-daniela-high", "es_ES-carlfm-x_low", "es_ES-davefx-medium", "es_ES-mls_10246-low",
    "es_ES-mls_9972-low", "es_ES-sharvard-medium", "es_MX-ald-medium", "es_MX-ald-x_low",
    "es_MX-claude-high",
]


def cargar_voz(nombre: str, raiz_voces: Path):
    from piper import PiperVoice

    modelo = raiz_voces / f"{nombre}.onnx"
    if not (modelo.exists() and Path(f"{modelo}.json").exists()):
        raiz_voces.mkdir(parents=True, exist_ok=True)
        resultado = subprocess.run(
            [sys.executable, "-m", "piper.download_voices", nombre, "--data-dir", str(raiz_voces)],
            capture_output=True, text=True)
        if resultado.returncode != 0 or not modelo.exists():
            raise RuntimeError(f"No se pudo descargar la voz {nombre}. Revisá la conexión.")
    return PiperVoice.load(modelo)


def remuestrear(muestras: np.ndarray, hz: int) -> np.ndarray:
    if hz == FRECUENCIA or not len(muestras):
        return muestras
    largo = round(len(muestras) * FRECUENCIA / hz)
    posiciones = np.arange(largo) * hz / FRECUENCIA
    return np.interp(posiciones, np.arange(len(muestras)), muestras).astype(np.int16)


def pcm(intervenciones: list[tuple[str, str]], voces: dict[str, str], obtener) -> np.ndarray:
    silencio = np.zeros(int(SILENCIO_SEGUNDOS * FRECUENCIA), dtype=np.int16)
    partes = []
    for locutor, frase in intervenciones:
        texto = formato.para_voz(frase)
        if not texto:
            continue
        if partes:
            partes.append(silencio)
        for trozo in obtener(voces[locutor]).synthesize(texto):
            muestras = np.frombuffer(trozo.audio_int16_bytes, dtype=np.int16)
            partes.append(remuestrear(muestras, trozo.sample_rate))
    if not partes:
        raise RuntimeError("El guion no tiene nada que leer.")
    return np.concatenate(partes)


def generar(guion: Path, destino: Path, voces: dict[str, str], raiz_voces: Path, cargar=None) -> None:
    intervenciones = formato.leer(guion.read_text("utf-8-sig"))
    cargar = cargar or cargar_voz
    cargadas = {}

    def obtener(nombre: str):
        if nombre not in cargadas:
            cargadas[nombre] = cargar(nombre, raiz_voces)
        return cargadas[nombre]

    codificador = lameenc.Encoder()
    codificador.set_bit_rate(96)
    codificador.set_in_sample_rate(FRECUENCIA)
    codificador.set_channels(1)
    codificador.set_quality(2)
    mp3 = codificador.encode(pcm(intervenciones, voces, obtener).tobytes()) + codificador.flush()
    proyecto.escribir_atomico(destino, bytes(mp3))
