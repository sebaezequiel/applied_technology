from types import SimpleNamespace

import numpy as np
import pytest

from podgen import audio
from podgen.guion.formato import ErrorGuion

VOCES = {"LOCUTOR_1": "a", "LOCUTOR_2": "b"}


class VozFalsa:
    def __init__(self, hz, registro, nombre):
        self.hz, self.registro, self.nombre = hz, registro, nombre

    def synthesize(self, texto):
        self.registro.append((self.nombre, texto))
        muestras = (np.sin(np.arange(self.hz) / 10) * 8000).astype(np.int16)  # 1 segundo
        yield SimpleNamespace(audio_int16_bytes=muestras.tobytes(), sample_rate=self.hz)


def _cargar(registro, hz=22050):
    return lambda nombre, raiz: VozFalsa(hz, registro, nombre)


def _guion(tmp_path, texto="LOCUTOR_1: Hola «x»[C1]\nLOCUTOR_2: Chau\n"):
    ruta = tmp_path / "g.txt"
    ruta.write_text(texto, "utf-8")
    return ruta


def test_genera_mp3(tmp_path):
    registro = []
    destino = tmp_path / "audio/cap_01.mp3"
    audio.generar(_guion(tmp_path), destino, VOCES, tmp_path, cargar=_cargar(registro))
    assert registro == [("a", "Hola «x»"), ("b", "Chau")]
    assert destino.stat().st_size > 1000


def test_remuestrea():
    datos = np.zeros(16000, dtype=np.int16)
    assert abs(len(audio.remuestrear(datos, 16000)) - 22050) <= 220


def test_pcm_une_con_silencio():
    pcm = audio.pcm([("LOCUTOR_1", "a"), ("LOCUTOR_2", "b")], VOCES, lambda n: VozFalsa(16000, [], n))
    assert abs(len(pcm) - (2 * 22050 + int(0.35 * 22050))) <= 440


def test_linea_mala_conserva_mp3(tmp_path):
    destino = tmp_path / "cap.mp3"
    destino.write_bytes(b"anterior")
    with pytest.raises(ErrorGuion) as e:
        audio.generar(_guion(tmp_path, "LOCUTOR_1: a\nsin locutor\n"), destino, VOCES, tmp_path,
                      cargar=_cargar([]))
    assert e.value.linea == 2
    assert destino.read_bytes() == b"anterior"


def test_voces_predeterminadas_disponibles():
    from podgen import proyecto
    assert set(proyecto.VOCES_PREDETERMINADAS.values()) <= set(audio.VOCES)
