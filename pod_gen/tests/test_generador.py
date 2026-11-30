import json

import pytest

from podgen import proyecto
from podgen.guion import generador
from podgen.proveedores.base import CupoAgotado, ErrorProveedor

CITA = "complexity is the enemy"
GUION = "LOCUTOR_1: Hablemos de «la complejidad es el enemigo»[C1].\nLOCUTOR_2: Dale."


class Falso:
    nombre = "falso"

    def __init__(self, max_caracteres=100_000, guion=GUION, cortar_en=None):
        self.max_caracteres = max_caracteres
        self.guion = guion
        self.cortar_en = cortar_en
        self.llamadas = []

    def generar(self, instrucciones, texto, esquema=None):
        if self.cortar_en == len(self.llamadas):
            self.cortar_en = None
            raise CupoAgotado()
        self.llamadas.append((instrucciones, texto, esquema))
        if esquema:
            return json.dumps({"idioma": "en", "ideas": ["idea clave uno"],
                               "citas": [CITA, "frase inventada"], "terminos": ["modulo"]})
        return self.guion


def _libro(tmp_path, *textos):
    return proyecto.crear(tmp_path, "Mi Libro", "", [(f"C{i}", t) for i, t in enumerate(textos, 1)])


def test_no_pierde_texto():
    texto = "\n\n".join(["una dos tres. " * 40, "palabra " * 300, "fin."])
    trozos = generador.cortar(texto, 200)
    assert all(len(t) <= 200 for t in trozos)
    assert " ".join(trozos).split() == texto.split()


def test_apertura_solo_primero(tmp_path):
    c = _libro(tmp_path, f"{CITA}.", "otro texto")
    assert generador.generar_capitulo(c, 1, Falso()) == ["cap_01"]
    generador.generar_capitulo(c, 2, Falso())
    uno = (c / "guiones/cap_01.txt").read_text("utf-8")
    assert uno.startswith('LOCUTOR_1: Bienvenidos, hoy hablaremos de "Mi Libro"\n')
    assert "Bienvenidos" not in (c / "guiones/cap_02.txt").read_text("utf-8")
    assert "[C1]" in uno
    guardadas = json.loads((c / "guiones/cap_01.citas.json").read_text("utf-8"))
    assert guardadas == {"C1": CITA}


def test_apertura_primer_seleccionado(tmp_path):
    c = _libro(tmp_path, "indice", "texto")
    estado = proyecto.leer(c)
    estado["capitulos"][0]["seleccionado"] = False
    proyecto.guardar(c, estado)
    generador.generar_capitulo(c, 2, Falso())
    assert "Bienvenidos" in (c / "guiones/cap_02.txt").read_text("utf-8")


def test_dos_partes(tmp_path):
    c = _libro(tmp_path, "palabra " * 6001)
    assert generador.generar_capitulo(c, 1, Falso()) == ["cap_01_parte_1", "cap_01_parte_2"]
    assert "Bienvenidos" in (c / "guiones/cap_01_parte_1.txt").read_text("utf-8")
    assert "Bienvenidos" not in (c / "guiones/cap_01_parte_2.txt").read_text("utf-8")


def test_reusa_notas(tmp_path):
    c = _libro(tmp_path, "uno dos tres. " * 100)
    p = Falso(max_caracteres=500, cortar_en=2)
    with pytest.raises(CupoAgotado):
        generador.generar_capitulo(c, 1, p)
    generador.generar_capitulo(c, 1, p)
    pedidos = [t for _, t, e in p.llamadas if e]
    assert len(pedidos) == len(generador.cortar("uno dos tres. " * 100, 500))


def test_no_sobrescribe_guion(tmp_path):
    c = _libro(tmp_path, "texto")
    proyecto.escribir_atomico(c / "guiones/cap_01.txt", "editado a mano")
    p = Falso()
    generador.generar_capitulo(c, 1, p)
    assert (c / "guiones/cap_01.txt").read_text("utf-8") == "editado a mano"
    assert not [x for x in p.llamadas if not x[2]]


def test_ficha_pasa_al_siguiente(tmp_path):
    c = _libro(tmp_path, "texto", "texto")
    generador.generar_capitulo(c, 1, Falso())
    p = Falso()
    generador.generar_capitulo(c, 2, p)
    assert "idea clave uno" in p.llamadas[-1][1]


def test_reintenta_formato(tmp_path):
    c = _libro(tmp_path, "texto")
    p = Falso(guion="esto no es un guion")
    with pytest.raises(ErrorProveedor):
        generador.generar_capitulo(c, 1, p)
    assert len([x for x in p.llamadas if not x[2]]) == 3
    assert not (c / "guiones/cap_01.txt").exists()


class Secuencia(Falso):
    def __init__(self, *guiones):
        super().__init__()
        self.guiones = list(guiones)

    def generar(self, instrucciones, texto, esquema=None):
        if not esquema:
            self.guion = self.guiones.pop(0) if len(self.guiones) > 1 else self.guiones[0]
        return super().generar(instrucciones, texto, esquema)


SIN_TRADUCIR = f"LOCUTOR_1: Dice «{CITA}»[C1].\nLOCUTOR_2: Dale."


def test_cita_sin_traducir_se_reintenta(tmp_path):
    c = _libro(tmp_path, f"{CITA}.")
    p = Secuencia(SIN_TRADUCIR, GUION)
    generador.generar_capitulo(c, 1, p)
    pedidos = [x for x in p.llamadas if not x[2]]
    assert len(pedidos) == 2 and "traduc" in pedidos[1][1].lower()
    texto = (c / "guiones/cap_01.txt").read_text("utf-8")
    assert "la complejidad es el enemigo" in texto and CITA not in texto


def test_cita_que_nunca_se_traduce_no_detiene(tmp_path):
    c = _libro(tmp_path, f"{CITA}.")
    p = Secuencia(SIN_TRADUCIR)
    generador.generar_capitulo(c, 1, p)
    assert len([x for x in p.llamadas if not x[2]]) == 3
    assert (c / "guiones/cap_01.txt").exists()


def test_guion_nuevo_descarta_el_audio_viejo(tmp_path):
    c = _libro(tmp_path, "texto")
    proyecto.escribir_atomico(c / "audio/cap_01.mp3", b"viejo")
    generador.generar_capitulo(c, 1, Falso())
    assert not (c / "audio/cap_01.mp3").exists()


def test_guion_conservado_mantiene_su_audio(tmp_path):
    c = _libro(tmp_path, "texto")
    proyecto.escribir_atomico(c / "guiones/cap_01.txt", "editado")
    proyecto.escribir_atomico(c / "audio/cap_01.mp3", b"audio")
    generador.generar_capitulo(c, 1, Falso())
    assert (c / "audio/cap_01.mp3").read_bytes() == b"audio"
