import pytest

from podgen.guion import citas, formato


def test_leer():
    assert formato.leer("LOCUTOR_1: a\n\nLOCUTOR_2: b\n") == [("LOCUTOR_1", "a"), ("LOCUTOR_2", "b")]


@pytest.mark.parametrize("mala", ["hola", "LOCUTOR_3: x", "LOCUTOR_1:   "])
def test_linea_mala(mala):
    with pytest.raises(formato.ErrorGuion) as e:
        formato.leer(f"LOCUTOR_1: a\n{mala}\nLOCUTOR_2: b")
    assert e.value.linea == 2


def test_un_solo_locutor():
    with pytest.raises(formato.ErrorGuion):
        formato.leer("LOCUTOR_1: a\nLOCUTOR_1: b")


def test_para_voz():
    assert formato.para_voz("Dice **«x»**[C1] y # ya [C12].") == "Dice «x» y ya."


ORIGINAL = "He wrote: complexity is any-\nthing related  to the “structure” of a system."


def test_verificar():
    buena = 'complexity is anything related to the "structure" of a system'
    assert citas.verificar([buena, "complexity is a feature of good systems", ""], ORIGINAL) == [buena]


def test_depurar_ingles():
    guion = ("LOCUTOR_1: «una frase traducida que es bastante larga»[C1] y "
             "«otra frase inventada que también es larga» sobre «data lake».\n"
             "LOCUTOR_2: “esta cita tiene etiqueta que no existe”[C9]")
    limpio = citas.depurar(guion, {"C1": "x"}, "en")
    assert "«una frase traducida que es bastante larga»[C1]" in limpio
    assert "«otra frase" not in limpio and "otra frase inventada" in limpio
    assert "«data lake»" in limpio
    assert "[C9]" not in limpio and "“" not in limpio


def test_depurar_espanol_rechaza_cita_alterada():
    verificadas = {"C1": "la complejidad es el enemigo de todo diseño"}
    guion = ("LOCUTOR_1: «La complejidad es el enemigo de todo diseño»[C1]\n"
             "LOCUTOR_2: «la complejidad es el amigo de todo diseño»[C1]")
    lineas = citas.depurar(guion, verificadas, "es").split("\n")
    assert lineas[0].endswith("[C1]")
    assert "«" not in lineas[1] and "[C1]" not in lineas[1]
