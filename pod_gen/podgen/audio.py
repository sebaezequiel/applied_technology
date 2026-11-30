"""Guion -> MP3 con una voz por locutor.

Dos motores: edge-tts (en línea; envía el guion a Microsoft) y Piper (local).
"""

import subprocess
import sys
import time
from pathlib import Path

import lameenc
import numpy as np

from podgen import proyecto
from podgen.guion import formato

FRECUENCIA = 22050
SILENCIO_SEGUNDOS = 0.35

INTENTOS_EDGE = 5  # las voces multilingües cortan la conexión de forma intermitente

# Voces de edge-tts (masculinas) con el ajuste de tono de cada una.
# Las multilingües pronuncian en inglés los términos y títulos dentro del español.
VOCES_EDGE = {"en-US-AndrewMultilingualNeural": "+0Hz", "en-US-BrianMultilingualNeural": "+0Hz",
              "es-AR-TomasNeural": "+0Hz", "es-MX-JorgeNeural": "+15Hz"}

VOCES_PIPER = [
    "es_AR-daniela-high", "es_ES-carlfm-x_low", "es_ES-davefx-medium", "es_ES-mls_10246-low",
    "es_ES-mls_9972-low", "es_ES-sharvard-medium", "es_MX-ald-medium", "es_MX-ald-x_low",
    "es_MX-claude-high",
]

VOCES = [*VOCES_EDGE, *VOCES_PIPER]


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


def pedir_a_edge(texto: str, voz: str, tono: str) -> bytes:
    import edge_tts

    comunicar = edge_tts.Communicate(texto, voz, pitch=tono)
    sonido = b"".join(f["data"] for f in comunicar.stream_sync() if f["type"] == "audio")
    if not sonido:
        raise RuntimeError("respuesta sin audio")
    return sonido


def _mp3_de_edge(intervenciones: list[tuple[str, str]], voces: dict[str, str], pedir) -> bytes:
    """Un MP3 por intervención, todos con el mismo formato, puestos uno tras otro."""
    partes = []
    for locutor, frase in intervenciones:
        texto = formato.para_voz(frase)
        if not texto:
            continue
        voz = voces[locutor]
        for intento in range(1, INTENTOS_EDGE + 1):
            try:
                partes.append(pedir(texto, voz, VOCES_EDGE[voz]))
                break
            except Exception as error:
                if intento == INTENTOS_EDGE:
                    raise RuntimeError(
                        "No se pudo generar la voz con edge-tts. Revisá la conexión a internet "
                        f"({type(error).__name__}).") from error
                time.sleep(2 * intento)
    if not partes:
        raise RuntimeError("El guion no tiene nada que leer.")
    return b"".join(partes)


def generar(guion: Path, destino: Path, voces: dict[str, str], raiz_voces: Path,
            cargar=None, edge=None) -> None:
    intervenciones = formato.leer(guion.read_text("utf-8-sig"))
    en_linea = {voz in VOCES_EDGE for voz in voces.values()}
    if len(en_linea) > 1:
        raise RuntimeError("Las dos voces deben ser del mismo motor (edge-tts o Piper).")
    if en_linea == {True}:
        proyecto.escribir_atomico(
            destino, _mp3_de_edge(intervenciones, voces, edge or pedir_a_edge))
        return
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
