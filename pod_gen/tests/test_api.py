import pytest
from fastapi.testclient import TestClient

from podgen import api, cola, config, proyecto
from tests.test_importar import _epub

BASE = "http://127.0.0.1:8010"


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "clave-secreta")
    cfg = config.cargar(tmp_path)

    class Nada:
        nombre = "nada"

    def sonar(guion, destino, voces, raiz):
        proyecto.escribir_atomico(destino, b"mp3")

    c = cola.Cola(cfg, Nada(), Nada(), generar=lambda *a: [], sonar=sonar)
    return tmp_path, TestClient(api.crear_app(cfg, c), base_url=BASE)


def _subir(tmp_path, cliente):
    ruta = _epub(tmp_path / "l.epub")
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
        "titulo": " Otro ", "al_agotar": "ollama", "seleccion": [2],
        "voces": {"LOCUTOR_1": "es_ES-davefx-medium", "LOCUTOR_2": "es_MX-ald-medium"}})
    assert r.status_code == 200 and r.json()["titulo"] == "Otro"
    assert [c["seleccionado"] for c in r.json()["capitulos"]] == [False, True]
    for malo in ({"voces": {"LOCUTOR_1": "x", "LOCUTOR_2": "y"}}, {"al_agotar": "pagar"}, {"titulo": "  "}):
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
    assert "es_AR-daniela-high" in cliente.get("/api/voces").json()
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
