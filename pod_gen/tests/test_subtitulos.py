from pathlib import Path

from podgen import subtitulos


def _frases(texto, **opciones):
    return [frase for _, frase in subtitulos.partir(texto, **opciones)]


def test_parte_por_oracion():
    texto = "Hola. ¿Cómo va? «Bien», dijo… «Muy bien». Fin"
    assert _frases(texto) == ["Hola.", "¿Cómo va?", "«Bien», dijo…", "«Muy bien».", "Fin"]
    assert all(texto[i:].startswith(frase) for i, frase in subtitulos.partir(texto))


def test_no_parte_un_numero_decimal():
    assert _frases("Cuesta 3.5 veces más.") == ["Cuesta 3.5 veces más."]


def test_parte_oraciones_largas_por_la_puntuacion():
    primera = ("palabra " * 12).strip() + ","
    segunda = ("otra " * 20).strip() + "."
    assert _frases(f"{primera} {segunda}") == [primera, segunda]


def test_sin_puntuacion_parte_por_palabras():
    texto = ("palabra " * 60).strip()
    frases = _frases(texto)
    assert len(frases) > 1 and all(len(f) <= 140 for f in frases)
    assert " ".join(frases) == texto


def test_no_deja_una_palabra_suelta_al_final():
    texto = ("La definición dice que «la complejidad es cualquier cosa relacionada con la estructura "
             "de un sistema que dificulta su comprensión y modificación».")
    frases = _frases(texto)
    assert len(frases) == 2 and min(map(len, frases)) > 50
    assert " ".join(frases) == texto


def test_sin_maximo_solo_parte_por_oracion():
    larga = ("palabra, " * 40).strip() + "."
    assert _frases(larga + " Fin.", maximo=None) == [larga, "Fin."]


def test_alinea_con_las_marcas():
    palabras = [(0.1, "Hola"), (0.5, "mundo"), (1.2, "Qué"), (1.5, "tal")]
    assert subtitulos.alinear("Hola mundo. ¿Qué tal?", palabras, 10.0, 2.0) == [
        {"inicio": 10.0, "fin": 11.2, "texto": "Hola mundo."},
        {"inicio": 11.2, "fin": 12.0, "texto": "¿Qué tal?"},
    ]


def test_si_falta_la_primera_palabra_usa_la_siguiente_de_la_frase():
    # La voz lee "2026" como otras palabras: esas marcas no están en el texto.
    palabras = [(0.0, "Hola"), (1.0, "dos"), (1.2, "mil"), (1.8, "llega")]
    frases = subtitulos.alinear("Hola. 2026 llega.", palabras, 0.0, 3.0)
    assert [f["inicio"] for f in frases] == [0.0, 1.8]


def test_sin_marcas_reparte_el_tiempo_en_orden():
    frases = subtitulos.alinear("Uno dos. Tres cuatro. Cinco.", [], 5.0, 4.0)
    inicios = [f["inicio"] for f in frases]
    assert inicios[0] == 5.0 and inicios == sorted(inicios) and len(set(inicios)) == 3
    assert frases[-1]["fin"] == 9.0


def test_una_frase_sin_marcas_queda_entre_sus_vecinas():
    palabras = [(0.0, "Uno"), (2.0, "Tres")]
    inicios = [f["inicio"] for f in subtitulos.alinear("Uno. 22. Tres.", palabras, 0.0, 3.0)]
    assert 0.0 <= inicios[1] <= inicios[2] == 2.0


def test_ruta_junto_al_audio():
    assert subtitulos.ruta(Path("audio/cap_01.mp3")) == Path("audio/cap_01.subtitulos.json")
