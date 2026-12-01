import json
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


def _edge(registro, fallos=0):
    pendientes = [fallos]

    def pedir(texto, voz, tono):
        if pendientes[0]:
            pendientes[0] -= 1
            raise OSError("sin red")
        registro.append((texto, voz, tono))
        return f"<{voz}>".encode(), []

    return pedir


PAREJA = {"LOCUTOR_1": "es-AR-TomasNeural", "LOCUTOR_2": "es-MX-JorgeNeural"}


def test_edge_une_las_intervenciones(tmp_path):
    registro = []
    destino = tmp_path / "a.mp3"
    audio.generar(_guion(tmp_path), destino, PAREJA, tmp_path, edge=_edge(registro))
    assert registro == [("Hola «x»", "es-AR-TomasNeural", "+0Hz"), ("Chau", "es-MX-JorgeNeural", "+15Hz")]
    assert destino.read_bytes() == b"<es-AR-TomasNeural><es-MX-JorgeNeural>"


def test_edge_reintenta_y_si_falla_conserva_el_mp3(tmp_path, monkeypatch):
    monkeypatch.setattr(audio.time, "sleep", lambda s: None)
    destino = tmp_path / "a.mp3"
    audio.generar(_guion(tmp_path), destino, PAREJA, tmp_path, edge=_edge([], fallos=2))
    anterior = destino.read_bytes()
    with pytest.raises(RuntimeError, match="internet"):
        audio.generar(_guion(tmp_path), destino, PAREJA, tmp_path, edge=_edge([], fallos=99))
    assert destino.read_bytes() == anterior


def test_no_mezcla_motores(tmp_path):
    voces = {"LOCUTOR_1": "es-AR-TomasNeural", "LOCUTOR_2": "es_MX-ald-medium"}
    with pytest.raises(RuntimeError, match="mismo motor"):
        audio.generar(_guion(tmp_path), tmp_path / "a.mp3", voces, tmp_path)


def test_pareja_predeterminada():
    from podgen import proyecto
    assert proyecto.VOCES_PREDETERMINADAS == MULTILINGUES


MULTILINGUES = {"LOCUTOR_1": "en-US-AndrewMultilingualNeural",
                "LOCUTOR_2": "en-US-BrianMultilingualNeural"}


def test_las_multilingues_van_con_su_tono_natural(tmp_path):
    registro = []
    audio.generar(_guion(tmp_path), tmp_path / "a.mp3", MULTILINGUES, tmp_path, edge=_edge(registro))
    assert [(voz, tono) for _, voz, tono in registro] == [
        (MULTILINGUES["LOCUTOR_1"], "+0Hz"), (MULTILINGUES["LOCUTOR_2"], "+0Hz")]


def test_edge_aguanta_cuatro_cortes_seguidos(tmp_path, monkeypatch):
    monkeypatch.setattr(audio.time, "sleep", lambda s: None)
    destino = tmp_path / "a.mp3"
    audio.generar(_guion(tmp_path), destino, MULTILINGUES, tmp_path, edge=_edge([], fallos=4))
    assert destino.exists()


def _subtitulos(destino):
    return json.loads(destino.with_name("a.subtitulos.json").read_text("utf-8"))


def test_edge_guarda_subtitulos_con_tiempos_acumulados(tmp_path):
    def pedir(texto, voz, tono):  # 12000 bytes a 48 kbps son 2 segundos
        marcas = {"Uno. Dos.": [(0.1, "Uno"), (1.2, "Dos")], "Tres": [(0.1, "Tres")]}
        return b"x" * 12000, marcas[texto]

    destino = tmp_path / "a.mp3"
    audio.generar(_guion(tmp_path, "LOCUTOR_1: Uno. Dos.\nLOCUTOR_2: Tres [C1]\n"), destino, PAREJA,
                  tmp_path, edge=pedir)
    assert _subtitulos(destino) == [
        {"inicio": 0.0, "fin": 1.2, "texto": "Uno."},
        {"inicio": 1.2, "fin": 2.0, "texto": "Dos."},
        {"inicio": 2.0, "fin": 4.0, "texto": "Tres"},
    ]


def test_piper_guarda_subtitulos_contando_muestras(tmp_path):
    registro = []
    destino = tmp_path / "a.mp3"
    audio.generar(_guion(tmp_path, "LOCUTOR_1: Uno. Dos.\nLOCUTOR_2: Tres.\n"), destino, VOCES, tmp_path,
                  cargar=_cargar(registro))
    assert [texto for _, texto in registro] == ["Uno.", "Dos.", "Tres."]
    assert _subtitulos(destino) == [
        {"inicio": 0.0, "fin": 1.0, "texto": "Uno."},
        {"inicio": 1.0, "fin": 2.0, "texto": "Dos."},
        {"inicio": 2.35, "fin": 3.35, "texto": "Tres."},
    ]


def test_si_falla_conserva_audio_y_subtitulos(tmp_path, monkeypatch):
    monkeypatch.setattr(audio.time, "sleep", lambda s: None)
    destino = tmp_path / "a.mp3"
    audio.generar(_guion(tmp_path), destino, PAREJA, tmp_path, edge=_edge([]))
    antes = destino.read_bytes(), destino.with_name("a.subtitulos.json").read_bytes()
    with pytest.raises(RuntimeError):
        audio.generar(_guion(tmp_path, "LOCUTOR_1: Otro\nLOCUTOR_2: Texto\n"), destino, PAREJA, tmp_path,
                      edge=_edge([], fallos=99))
    assert (destino.read_bytes(), destino.with_name("a.subtitulos.json").read_bytes()) == antes


def test_edge_pide_marcas_por_palabra(monkeypatch):
    import edge_tts

    pedidos = []

    class Falso:
        def __init__(self, texto, voz, **opciones):
            pedidos.append(opciones)

        def stream_sync(self):
            yield {"type": "audio", "data": b"ab"}
            yield {"type": "WordBoundary", "offset": 12_500_000, "duration": 1, "text": "Hola"}

    monkeypatch.setattr(edge_tts, "Communicate", Falso)
    assert audio.pedir_a_edge("Hola", "v", "+0Hz") == (b"ab", [(1.25, "Hola")])
    assert pedidos == [{"pitch": "+0Hz", "boundary": "WordBoundary"}]
