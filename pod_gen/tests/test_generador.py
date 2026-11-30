import json

import pytest

from podgen import proyecto
from podgen.guion import generador
from podgen.proveedores.base import CupoAgotado, ErrorProveedor

CITA = "complexity is the enemy"
GUION = "LOCUTOR_1: Hablemos de «la complejidad es el enemigo»[C1].\nLOCUTOR_2: Dale."


ESQUEMA = [
    {"tema": "tema uno", "puntos": ["punto A"], "citas": ["C1"]},
    {"tema": "tema dos", "puntos": ["punto B"], "citas": ["C1", "C9"]},
]


class Falso:
    nombre = "falso"

    def __init__(self, max_caracteres=100_000, guion=GUION, cortar_en=None, segmentos=ESQUEMA):
        self.segmentos = segmentos
        self.max_caracteres = max_caracteres
        self.guion = guion
        self.cortar_en = cortar_en
        self.llamadas = []

    def generar(self, instrucciones, texto, esquema=None):
        if self.cortar_en == len(self.llamadas):
            self.cortar_en = None
            raise CupoAgotado()
        self.llamadas.append((instrucciones, texto, esquema))
        if esquema and "segmentos" in esquema["properties"]:
            return json.dumps({"segmentos": self.segmentos})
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
    pedidos = [t for i, t, e in p.llamadas if i == generador.INSTRUCCIONES_NOTAS]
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
    assert len(pedidos) == 3 and "traduc" in pedidos[1][1].lower()
    texto = (c / "guiones/cap_01.txt").read_text("utf-8")
    assert "la complejidad es el enemigo" in texto and CITA not in texto


def test_cita_que_nunca_se_traduce_no_detiene(tmp_path):
    c = _libro(tmp_path, f"{CITA}.")
    p = Secuencia(SIN_TRADUCIR)
    generador.generar_capitulo(c, 1, p)
    assert len([x for x in p.llamadas if not x[2]]) == 6  # 3 intentos por segmento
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


def _segmentos(p):
    return [texto for _, texto, e in p.llamadas if not e]


class PorTurnos(Falso):
    """Cada segmento devuelve líneas distintas."""

    def generar(self, instrucciones, texto, esquema=None):
        if not esquema:
            n = len(_segmentos(self)) + 1
            self.guion = f"LOCUTOR_1: parte {n}.\nLOCUTOR_2: sigue {n}."
        return super().generar(instrucciones, texto, esquema)


def test_un_pedido_por_segmento_y_se_unen_en_orden(tmp_path):
    c = _libro(tmp_path, "texto")
    p = PorTurnos()
    generador.generar_capitulo(c, 1, p)
    assert len(p.llamadas) == 4  # notas, esquema y dos segmentos
    lineas = (c / "guiones/cap_01.txt").read_text("utf-8").splitlines()[1:]
    assert lineas == ["LOCUTOR_1: parte 1.", "LOCUTOR_2: sigue 1.",
                      "LOCUTOR_1: parte 2.", "LOCUTOR_2: sigue 2."]


def test_cada_segmento_recibe_su_tema_sus_citas_y_lo_anterior(tmp_path):
    c = _libro(tmp_path, f"{CITA}.")
    p = PorTurnos()
    generador.generar_capitulo(c, 1, p)
    uno, dos = _segmentos(p)
    assert "Apertura" in uno and "Cierre" not in uno
    assert "Cierre" in dos and "Apertura" not in dos
    assert "punto A" in uno and "punto B" not in uno and "punto B" in dos
    assert "sigue 1." in dos
    # C1 ya se asignó al primero y C9 no existe
    assert f"[C1] {CITA}" in uno and CITA not in dos and "C9" not in dos


def test_reanuda_sin_repetir_esquema_ni_segmentos(tmp_path):
    c = _libro(tmp_path, "texto")
    p = PorTurnos(cortar_en=3)  # sin cupo en el segundo segmento
    with pytest.raises(CupoAgotado):
        generador.generar_capitulo(c, 1, p)
    generador.generar_capitulo(c, 1, p)
    assert len(p.llamadas) == 4
    assert "parte 1." in (c / "guiones/cap_01.txt").read_text("utf-8")


def test_borrar_el_guion_lo_escribe_de_nuevo(tmp_path):
    c = _libro(tmp_path, "texto")
    generador.generar_capitulo(c, 1, Falso())
    (c / "guiones/cap_01.txt").unlink()
    p = Falso()
    generador.generar_capitulo(c, 1, p)
    assert len(p.llamadas) == 3  # esquema y segmentos; las notas sí se reutilizan


@pytest.mark.parametrize("segmentos", [[], [ESQUEMA[0]], "nada", [{"tema": "x"}, {"tema": "y"}]])
def test_esquema_invalido_se_reintenta_y_falla(tmp_path, segmentos):
    c = _libro(tmp_path, "texto")
    p = Falso(segmentos=segmentos)
    with pytest.raises(ErrorProveedor, match="esquema"):
        generador.generar_capitulo(c, 1, p)
    assert len(p.llamadas) == 4  # notas y tres intentos


def test_no_mas_de_cinco_segmentos(tmp_path):
    c = _libro(tmp_path, "texto")
    p = Falso(segmentos=ESQUEMA * 4)
    generador.generar_capitulo(c, 1, p)
    assert len(_segmentos(p)) == 5


@pytest.mark.parametrize("dicho, queda", [
    ("Exactamente. Eso mueve el problema.", "Eso mueve el problema."),
    ("¡Exacto!, pero hay un costo.", "Pero hay un costo."),
    ("Totalmente. ¡Exacto! ¿Y el costo?", "¿Y el costo?"),
    ("Justo de eso se trata. Hay que integrarlo.", "Hay que integrarlo."),
    ("Justamente por eso importa.", "Justamente por eso importa."),
    ("Totalmente de acuerdo no estoy.", "Totalmente de acuerdo no estoy."),
])
def test_quita_muletillas_al_empezar(dicho, queda):
    assert generador.sin_muletillas([("LOCUTOR_1", dicho)]) == [("LOCUTOR_1", queda)]


def test_una_intervencion_que_era_solo_muletilla_desaparece(tmp_path):
    c = _libro(tmp_path, "texto")
    p = Falso(guion="LOCUTOR_1: Idea.\nLOCUTOR_2: ¡Exactamente!\nLOCUTOR_2: Exacto, aunque dudo.")
    generador.generar_capitulo(c, 1, p)
    texto = (c / "guiones/cap_01.txt").read_text("utf-8")
    assert "xact" not in texto and "LOCUTOR_2: Aunque dudo." in texto
    assert len(_segmentos(p)) == 2  # limpiar no gasta pedidos


ANECDOTA = "LOCUTOR_1: Sigamos.\nLOCUTOR_2: He visto proyectos así."


def test_anecdota_inventada_se_reintenta(tmp_path):
    c = _libro(tmp_path, "texto")
    p = Secuencia(ANECDOTA, GUION)
    generador.generar_capitulo(c, 1, p)
    pedidos = _segmentos(p)
    assert len(pedidos) == 3 and "anécdota" in pedidos[1]
    assert "He visto" not in (c / "guiones/cap_01.txt").read_text("utf-8")


def test_anecdota_persistente_no_detiene(tmp_path):
    c = _libro(tmp_path, "texto")
    p = Secuencia(ANECDOTA)
    generador.generar_capitulo(c, 1, p)
    assert len(_segmentos(p)) == 6
    assert (c / "guiones/cap_01.txt").exists()


@pytest.mark.parametrize("frase, es", [
    ("En mi experiencia, falla.", True), ("A mí me pasó algo igual.", True),
    ("Trabajé en un sistema así.", True), ("Una vez tuve ese error.", True),
    ("¿Has visto cómo crece?", False), ("Imagina que trabajas ahí.", False),
])
def test_reconoce_anecdotas(frase, es):
    assert bool(generador.ANECDOTAS.search(frase)) is es


@pytest.mark.parametrize("frase, es", [
    ("El texto señala que In modular design, a software system is divided up into modules.", True),
    ("Dice «Complexity increases inevitable over the life of any program.»[C2]", True),
    ("Montamos el hosting en un cluster y el load balancer reparte el tráfico.", False),
    ("A mí no me parece que el deploy sea el problema de la interfaz.", False),
    ("El libro se llama The Art of Doing the Work y trata de esto.", False),
])
def test_distingue_frases_de_terminos_en_ingles(frase, es):
    assert generador.hay_ingles(frase, ["The Art of Doing the Work"]) is es


EN_INGLES = "LOCUTOR_1: The system is divided into small modules.\nLOCUTOR_2: Dale."


def test_frase_en_ingles_se_reintenta(tmp_path):
    c = _libro(tmp_path, "texto")
    p = Secuencia(EN_INGLES, GUION)
    generador.generar_capitulo(c, 1, p)
    pedidos = _segmentos(p)
    assert len(pedidos) == 3 and "frases en inglés" in pedidos[1]
    assert "divided" not in (c / "guiones/cap_01.txt").read_text("utf-8")
