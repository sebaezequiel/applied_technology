"""Guion -> MP3 con una voz por locutor, más las frases con sus tiempos para los subtítulos.

Dos motores: edge-tts (en línea; envía el guion a Microsoft) y Piper (local).
"""

import json
import subprocess
import sys
import time
from pathlib import Path

import lameenc
import numpy as np

from podgen import proyecto, subtitulos
from podgen.guion import formato

FRECUENCIA = 22050
SILENCIO_SEGUNDOS = 0.35

BYTES_POR_SEGUNDO_EDGE = 6000  # MP3 de 48 kbps constantes, el formato fijo de edge-tts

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


def pcm(intervenciones: list[tuple[str, str]], voces: dict[str, str], obtener,
        frases: list | None = None) -> np.ndarray:
    """Muestras de todo el guion. En `frases` se anotan los tiempos de los subtítulos."""
    silencio = np.zeros(int(SILENCIO_SEGUNDOS * FRECUENCIA), dtype=np.int16)
    partes, muestras_hechas = [], 0
    for locutor, frase in intervenciones:
        texto = formato.para_voz(frase)
        if not texto:
            continue
        if partes:
            partes.append(silencio)
            muestras_hechas += len(silencio)
        # Oración por oración, para saber cuándo suena cada una.
        for _, oracion in subtitulos.partir(texto, maximo=None):
            antes = muestras_hechas
            for trozo in obtener(voces[locutor]).synthesize(oracion):
                muestras = np.frombuffer(trozo.audio_int16_bytes, dtype=np.int16)
                partes.append(remuestrear(muestras, trozo.sample_rate))
                muestras_hechas += len(partes[-1])
            if frases is not None:
                frases += subtitulos.alinear(
                    oracion, [], antes / FRECUENCIA, (muestras_hechas - antes) / FRECUENCIA)
    if not partes:
        raise RuntimeError("El guion no tiene nada que leer.")
    return np.concatenate(partes)


def pedir_a_edge(texto: str, voz: str, tono: str) -> tuple[bytes, list[tuple[float, str]]]:
    """El MP3 y (segundo, palabra) de cada palabra dicha."""
    import edge_tts

    comunicar = edge_tts.Communicate(texto, voz, pitch=tono, boundary="WordBoundary")
    sonido, palabras = bytearray(), []
    for parte in comunicar.stream_sync():
        if parte["type"] == "audio":
            sonido += parte["data"]
        elif parte["type"] == "WordBoundary":  # los tiempos vienen en unidades de 100 ns
            palabras.append((parte["offset"] / 10_000_000, parte["text"]))
    if not sonido:
        raise RuntimeError("respuesta sin audio")
    return bytes(sonido), palabras


def _mp3_de_edge(intervenciones: list[tuple[str, str]], voces: dict[str, str],
                 pedir) -> tuple[bytes, list[dict]]:
    """Un MP3 por intervención, todos con el mismo formato, puestos uno tras otro."""
    partes, frases, segundos = [], [], 0.0
    for locutor, frase in intervenciones:
        texto = formato.para_voz(frase)
        if not texto:
            continue
        voz = voces[locutor]
        for intento in range(1, INTENTOS_EDGE + 1):
            try:
                sonido, palabras = pedir(texto, voz, VOCES_EDGE[voz])
                break
            except Exception as error:
                if intento == INTENTOS_EDGE:
                    raise RuntimeError(
                        "No se pudo generar la voz con edge-tts. Revisá la conexión a internet "
                        f"({type(error).__name__}).") from error
                time.sleep(2 * intento)
        duracion = len(sonido) / BYTES_POR_SEGUNDO_EDGE
        frases += subtitulos.alinear(texto, palabras, segundos, duracion)
        segundos += duracion
        partes.append(sonido)
    if not partes:
        raise RuntimeError("El guion no tiene nada que leer.")
    return b"".join(partes), frases


def _guardar(destino: Path, mp3: bytes, frases: list[dict]) -> None:
    # El MP3 va último: su existencia es lo que marca el episodio como hecho.
    proyecto.escribir_atomico(subtitulos.ruta(destino), json.dumps(frases, ensure_ascii=False))
    proyecto.escribir_atomico(destino, mp3)


def generar(guion: Path, destino: Path, voces: dict[str, str], raiz_voces: Path,
            cargar=None, edge=None) -> None:
    intervenciones = formato.leer(guion.read_text("utf-8-sig"))
    en_linea = {voz in VOCES_EDGE for voz in voces.values()}
    if len(en_linea) > 1:
        raise RuntimeError("Las dos voces deben ser del mismo motor (edge-tts o Piper).")
    if en_linea == {True}:
        _guardar(destino, *_mp3_de_edge(intervenciones, voces, edge or pedir_a_edge))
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
    frases: list[dict] = []
    muestras = pcm(intervenciones, voces, obtener, frases)
    mp3 = codificador.encode(muestras.tobytes()) + codificador.flush()
    _guardar(destino, bytes(mp3), frases)
