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
    assert "al_agotar" not in estado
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


def test_config_experiential(tmp_path, monkeypatch):
    for v in ("EXPERIENTIAL_API_KEY", "DEEPSEEK_MODEL", "GPT_MODEL"):
        monkeypatch.delenv(v, raising=False)
    (tmp_path / ".env").write_text(
        "EXPERIENTIAL_API_KEY=xpl\nDEEPSEEK_MODEL=ds\nGPT_MODEL=luna\n", encoding="utf-8")
    c = config.cargar(tmp_path)
    assert (c.experiential_api_key, c.deepseek_model, c.gpt_model) == ("xpl", "ds", "luna")
    assert "xpl" not in repr(c)


def test_carpeta_de_datos(tmp_path, monkeypatch):
    monkeypatch.delenv("POD_GEN_DATA_DIR")
    assert config.cargar(tmp_path).raiz_libros == config.DATOS_PREDETERMINADOS
    (tmp_path / ".env").write_text(f"POD_GEN_DATA_DIR={tmp_path / 'otra'}\n", encoding="utf-8")
    c = config.cargar(tmp_path)
    assert (c.raiz_libros, c.raiz_voces) == (tmp_path / "otra", tmp_path / "otra" / "voces")


def test_migrar_mueve_sin_pisar(tmp_path):
    raiz, datos = tmp_path / "pod_gen", tmp_path / "datos"
    for nombre in ("podcast_a", "podcast_b", "voces", "_seguridad", "podgen", "web"):
        (raiz / nombre).mkdir(parents=True)
        (raiz / nombre / "x.txt").write_text(nombre, encoding="utf-8")
    (datos / "podcast_b").mkdir(parents=True)
    (datos / "podcast_b" / "x.txt").write_text("el nuevo", encoding="utf-8")
    movidos = config.migrar(raiz, datos)
    assert sorted(movidos) == ["_seguridad", "podcast_a", "voces"]
    assert (datos / "podcast_a" / "x.txt").read_text(encoding="utf-8") == "podcast_a"
    assert (datos / "podcast_b" / "x.txt").read_text(encoding="utf-8") == "el nuevo"
    assert (raiz / "podcast_b").exists() and (raiz / "podgen").exists() and (raiz / "web").exists()
    assert config.migrar(raiz, datos) == []
    assert config.migrar(datos, datos) == []
