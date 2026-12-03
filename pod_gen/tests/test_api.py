import pytest
from fastapi.testclient import TestClient

from podgen import api, cola, config, proyecto
from tests.test_importar import PNG, _epub

BASE = "http://127.0.0.1:8010"


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "clave-secreta")
    cfg = config.cargar(tmp_path)

    class Nada:
        nombre = "nada"

    def sonar(guion, destino, voces, raiz):
        proyecto.escribir_atomico(destino, b"mp3")

    c = cola.Cola(cfg, [Nada()], generar=lambda *a: [], sonar=sonar)
    return tmp_path, TestClient(api.crear_app(cfg, c), base_url=BASE)


def _subir(tmp_path, cliente, portada=None):
    ruta = _epub(tmp_path / "l.epub", portada=portada)
    return cliente.post("/api/libros", files={"archivo": ("l.epub", ruta.read_bytes())})


def test_subir_y_ver(entorno):
    tmp, cliente = entorno
    r = _subir(tmp, cliente)
    assert r.status_code == 201
    libro = r.json()["id"]
    assert [x["id"] for x in cliente.get("/api/libros").json()] == [libro]
    datos = cliente.get(f"/api/libros/{libro}").json()
    assert [c["titulo"] for c in datos["capitulos"]] == ["Primero", "Segundo"]
    assert "clave-secreta" not in r.text + str(datos)


def test_invalido(entorno):
    _, cliente = entorno
    r = cliente.post("/api/libros", files={"archivo": ("x.pdf", b"basura")})
    assert r.status_code == 400 and "dañado" in r.json()["detail"]
    assert cliente.get("/api/libros").json() == []


def test_patch(entorno):
    tmp, cliente = entorno
    libro = _subir(tmp, cliente).json()["id"]
    r = cliente.patch(f"/api/libros/{libro}", json={
        "titulo": " Otro ", "seleccion": [2],
        "voces": {"LOCUTOR_1": "es_ES-davefx-medium", "LOCUTOR_2": "es_MX-ald-medium"}})
    assert r.status_code == 200 and r.json()["titulo"] == "Otro"
    assert [c["seleccionado"] for c in r.json()["capitulos"]] == [False, True]
    for malo in ({"voces": {"LOCUTOR_1": "x", "LOCUTOR_2": "y"}}, {"titulo": "  "}):
        assert cliente.patch(f"/api/libros/{libro}", json=malo).status_code == 422


def test_guion_audio_y_regenerar(entorno):
    tmp, cliente = entorno
    libro = _subir(tmp, cliente).json()["id"]
    proyecto.escribir_atomico(tmp / libro / "guiones/cap_01.txt", "LOCUTOR_1: a\nLOCUTOR_2: b\n")
    assert cliente.get(f"/api/libros/{libro}/guiones/cap_01").text.startswith("LOCUTOR_1")
    assert cliente.get(f"/api/libros/{libro}/audio/cap_01").status_code == 404
    assert cliente.post(f"/api/libros/{libro}/audio/cap_01").status_code == 200
    assert cliente.get(f"/api/libros/{libro}/audio/cap_01").content == b"mp3"


@pytest.mark.parametrize("ruta", [
    "/api/libros/..", "/api/libros/%2e%2e", "/api/libros/podcast_no",
    "/api/libros/{id}/guiones/..%5C..%5C.env", "/api/libros/{id}/audio/%2e%2e"])
def test_rutas_fuera(entorno, ruta):
    tmp, cliente = entorno
    libro = _subir(tmp, cliente).json()["id"]
    r = cliente.get(ruta.format(id=libro))
    assert r.status_code == 404 or "LOCUTOR" not in r.text and "clave-secreta" not in r.text
    assert "clave-secreta" not in r.text


def test_host_y_origen_ajenos(entorno):
    _, cliente = entorno
    assert cliente.get("/api/libros", headers={"host": "malo.com"}).status_code == 400
    assert cliente.post("/api/pausar", headers={"origin": "http://malo.com"}).status_code == 403
    assert cliente.post("/api/pausar", headers={"origin": BASE}).status_code == 200


def test_pagina_y_voces(entorno):
    _, cliente = entorno
    assert "pod_gen" in cliente.get("/").text
    assert "es-AR-TomasNeural" in cliente.get("/api/voces").json()
    assert cliente.get("/api/situacion").json()["activo"] is False


def test_epub_con_estructura_rota(entorno):
    import io
    import zipfile

    _, cliente = entorno
    datos = io.BytesIO()
    with zipfile.ZipFile(datos, "w") as z:
        z.writestr("META-INF/container.xml",
                   '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="no.opf" media-type="application/oebps-package+xml"/>'
                   "</rootfiles></container>")
    r = cliente.post("/api/libros", files={"archivo": ("x.epub", datos.getvalue())})
    assert r.status_code == 400 and "dañado" in r.json()["detail"]
    assert cliente.get("/api/libros").json() == []


def test_portada(entorno):
    tmp, cliente = entorno
    libro = _subir(tmp, cliente, portada=PNG).json()
    url = f"/api/libros/{libro['id']}/portada"
    assert libro["portada"] == url
    assert cliente.get("/api/libros").json() == [
        {"id": libro["id"], "titulo": "Mi libro", "autor": "Ana", "portada": url, "episodios": 0}]
    r = cliente.get(url)
    assert r.content == PNG and r.headers["content-type"] == "image/png"


def test_libro_sin_portada_ni_la_clave_en_su_estado(entorno):
    tmp, cliente = entorno
    libro = _subir(tmp, cliente).json()["id"]
    estado = proyecto.leer(tmp / libro)
    estado.pop("portada")  # un libro cargado con la versión anterior
    proyecto.guardar(tmp / libro, estado)
    assert cliente.get(f"/api/libros/{libro}").json()["portada"] is None
    assert cliente.get("/api/libros").json()[0]["portada"] is None
    assert cliente.get(f"/api/libros/{libro}/portada").status_code == 404


def test_subtitulos_y_audios(entorno):
    tmp, cliente = entorno
    libro = _subir(tmp, cliente).json()["id"]
    carpeta = tmp / libro
    estado = proyecto.leer(carpeta)
    estado["capitulos"][0]["episodios"] = ["cap_01"]
    proyecto.guardar(carpeta, estado)
    proyecto.escribir_atomico(carpeta / "audio/cap_01.subtitulos.json",
                              '[{"inicio": 0, "fin": 1, "texto": "a"}]')
    url = f"/api/libros/{libro}/subtitulos/cap_01"
    assert cliente.get(url).status_code == 404  # sin audio no hay subtítulos que mostrar
    assert cliente.get(f"/api/libros/{libro}").json()["audios"] == []
    proyecto.escribir_atomico(carpeta / "audio/cap_01.mp3", b"mp3")
    assert cliente.get(url).json() == [{"inicio": 0, "fin": 1, "texto": "a"}]
    assert cliente.get(f"/api/libros/{libro}").json()["audios"] == ["cap_01"]
    assert cliente.get("/api/libros").json()[0]["episodios"] == 1
    assert cliente.get(f"/api/libros/{libro}/subtitulos/cap_02").status_code == 404


def test_audio_permite_saltar(entorno):
    tmp, cliente = entorno
    libro = _subir(tmp, cliente).json()["id"]
    proyecto.escribir_atomico(tmp / libro / "audio/cap_01.mp3", b"0123456789")
    r = cliente.get(f"/api/libros/{libro}/audio/cap_01", headers={"range": "bytes=2-4"})
    assert r.status_code == 206 and r.content == b"234"


def test_duracion_de_cada_audio(entorno):
    tmp, cliente = entorno
    libro = _subir(tmp, cliente).json()["id"]
    proyecto.escribir_atomico(tmp / libro / "audio/cap_01.mp3", b"mp3")
    proyecto.escribir_atomico(tmp / libro / "audio/cap_01.subtitulos.json",
                              '[{"texto": "a", "inicio": 0, "fin": 2.5},'
                              ' {"texto": "b", "inicio": 2.5, "fin": 754.26}]')
    proyecto.escribir_atomico(tmp / libro / "audio/cap_02.mp3", b"mp3")  # sin subtítulos
    datos = cliente.get(f"/api/libros/{libro}").json()
    assert datos["duraciones"] == {}  # ningún capítulo tiene episodios todavía
    estado = proyecto.leer(tmp / libro)
    estado["capitulos"][0]["episodios"] = ["cap_01"]
    estado["capitulos"][1]["episodios"] = ["cap_02"]
    proyecto.guardar(tmp / libro, estado)
    datos = cliente.get(f"/api/libros/{libro}").json()
    assert datos["duraciones"] == {"cap_01": 754.3, "cap_02": None}


def test_eliminar_libro(entorno):
    tmp, cliente = entorno
    libro = _subir(tmp, cliente).json()["id"]
    assert cliente.delete(f"/api/libros/{libro}").status_code == 204
    assert not (tmp / libro).exists()
    assert cliente.get("/api/libros").json() == []
    assert cliente.delete(f"/api/libros/{libro}").status_code == 404
    assert cliente.delete("/api/libros/..").status_code in (404, 405)


def test_no_se_elimina_un_libro_en_proceso(entorno, monkeypatch):
    tmp, cliente = entorno
    libro = _subir(tmp, cliente).json()["id"]
    monkeypatch.setattr(cola.Cola, "ocupado_con", lambda self, carpeta: True)
    assert cliente.delete(f"/api/libros/{libro}").status_code == 409
    assert (tmp / libro / "estado.json").exists()


def test_orden_de_prioridad_de_los_modelos(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "gemini-lite")
    for v in ("DEEPSEEK_MODEL", "GPT_MODEL", "OLLAMA_MODEL"):
        monkeypatch.delenv(v, raising=False)
    assert [p.nombre for p in api.modelos(config.cargar(tmp_path))] == [
        "experiential:deepseek-v4.1-flash:free", "experiential:gpt-6-luna:free",
        "gemini:gemini-lite", "ollama:qwen2.5:7b"]
