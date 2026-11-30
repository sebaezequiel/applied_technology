import os

import pytest

from podgen import config, proyecto


def test_crear_no_pisa(tmp_path):
    a = proyecto.crear(tmp_path, "Fundamentals of Data Engineering", "", [("Uno", "hola mundo")])
    b = proyecto.crear(tmp_path, "Fundamentals of Data Engineering", "", [("Uno", "otro")])
    assert a.name == "podcast_fundamentals_of_data_engineering"
    assert b.name == a.name + "_2"
    assert (a / "capitulos/cap_01.txt").read_text("utf-8") == "hola mundo"
    estado = proyecto.leer(a)
    assert estado["voces"] == {"LOCUTOR_1": "en-US-AndrewMultilingualNeural",
                               "LOCUTOR_2": "en-US-BrianMultilingualNeural"}
    assert estado["al_agotar"] == "esperar"
    cap = estado["capitulos"][0]
    assert (cap["numero"], cap["palabras"], cap["estado"], cap["seleccionado"]) == (1, 2, "pendiente", True)


def test_nombre_peligroso(tmp_path):
    c = proyecto.crear(tmp_path, r'..\..: "x"?', "", [("Uno", "t")])
    assert c.parent == tmp_path


def test_escritura_atomica_falla_sin_danar(tmp_path, monkeypatch):
    r = tmp_path / "estado.json"
    r.write_text("viejo")

    def falla(*a):
        raise OSError("corte")

    monkeypatch.setattr(os, "replace", falla)
    with pytest.raises(OSError):
        proyecto.escribir_atomico(r, "nuevo")
    assert r.read_text() == "viejo"
    assert list(tmp_path.iterdir()) == [r]


def test_ficha_se_reemplaza(tmp_path):
    proyecto.actualizar_ficha(tmp_path, 1, "alfa")
    proyecto.actualizar_ficha(tmp_path, 2, "gama")
    proyecto.actualizar_ficha(tmp_path, 1, "beta")
    f = proyecto.leer_ficha(tmp_path)
    assert f.count("## cap_01") == 1
    assert "beta" in f and "gama" in f and "alfa" not in f
    assert f.index("cap_01") < f.index("cap_02")


def test_config(tmp_path, monkeypatch):
    for v in ("GEMINI_API_KEY", "GEMINI_MODEL", "OLLAMA_MODEL"):
        monkeypatch.delenv(v, raising=False)
    (tmp_path / ".env").write_text("GEMINI_API_KEY=abc\n", encoding="utf-8-sig")
    c = config.cargar(tmp_path)
    assert c.gemini_api_key == "abc"
    assert (c.gemini_model, c.ollama_model, c.ollama_num_ctx) == ("gemini-3.8-flash", "qwen2.5:7b", 8192)
    assert c.raiz_voces == tmp_path / "voces"
    assert "abc" not in repr(c)
