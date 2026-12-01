import mimetypes

import pytest
from fastapi.testclient import TestClient

from podgen import api, cola, config, seguridad

LOCAL = "http://127.0.0.1:8010"
REMOTO = "https://mi-pc.red.ts.net:8443"
CLAVE = "una-clave-larga"


@pytest.fixture
def entorno(tmp_path):
    class Nada:
        nombre = "nada"

    cfg = config.cargar(tmp_path)
    app = api.crear_app(cfg, cola.Cola(cfg, Nada(), Nada()))
    api.freno.reiniciar()
    return tmp_path, lambda base: TestClient(app, base_url=base)


def _dentro(entorno):
    tmp, cliente = entorno
    seguridad.guardar_clave(tmp, CLAVE)
    remoto = cliente(REMOTO)
    assert remoto.post("/api/sesion", json={"clave": CLAVE}).status_code == 204
    return remoto


def test_en_la_pc_no_se_pide_clave(entorno):
    _, cliente = entorno
    local = cliente(LOCAL)
    assert local.get("/api/libros").status_code == 200
    assert local.get("/api/sesion").json() == {"local": True, "configurada": False, "activa": True}


@pytest.mark.parametrize("metodo,ruta", [
    ("get", "/api/libros"), ("post", "/api/libros"), ("get", "/api/situacion"), ("get", "/api/voces"),
    ("get", "/api/libros/podcast_x/audio/cap_01"), ("post", "/api/pausar"), ("get", "/api/no_existe")])
def test_desde_fuera_hace_falta_sesion(entorno, metodo, ruta):
    tmp, cliente = entorno
    seguridad.guardar_clave(tmp, CLAVE)
    assert getattr(cliente(REMOTO), metodo)(ruta).status_code == 401


@pytest.mark.parametrize("ruta", ["/", "/index.html", "/app.js", "/styles.css"])
def test_la_pagina_se_entrega_sin_sesion(entorno, ruta):
    _, cliente = entorno
    assert cliente(REMOTO).get(ruta).status_code == 200


@pytest.mark.parametrize("cabecera", [
    "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "forwarded", "tailscale-user-login"])
def test_por_un_proxy_no_cuenta_como_la_pc(entorno, cabecera):
    _, cliente = entorno
    local = cliente(LOCAL)
    assert local.get("/api/libros", headers={cabecera: "x"}).status_code == 401
    assert local.get("/api/sesion", headers={cabecera: "x"}).json()["local"] is False


def test_sin_clave_creada_no_se_entra_desde_fuera(entorno):
    _, cliente = entorno
    remoto = cliente(REMOTO)
    assert remoto.get("/api/sesion").json() == {"local": False, "configurada": False, "activa": False}
    assert remoto.post("/api/sesion", json={"clave": CLAVE}).status_code == 503


def test_entrar_y_salir(entorno):
    tmp, cliente = entorno
    seguridad.guardar_clave(tmp, CLAVE)
    remoto = cliente(REMOTO)
    assert remoto.post("/api/sesion", json={"clave": "otra"}).status_code == 401
    r = remoto.post("/api/sesion", json={"clave": CLAVE})
    cookie = r.headers["set-cookie"].lower()
    assert r.status_code == 204 and cookie.startswith("podgen_sesion=")
    assert all(x in cookie for x in ("httponly", "secure", "samesite=strict"))
    assert remoto.get("/api/libros").status_code == 200
    assert remoto.delete("/api/sesion").status_code == 204
    assert remoto.get("/api/libros").status_code == 401


def test_la_clave_no_queda_en_disco(entorno):
    tmp, _ = entorno
    seguridad.guardar_clave(tmp, CLAVE)
    assert CLAVE not in (tmp / "_seguridad/clave.json").read_text("utf-8")
    with pytest.raises(seguridad.ClaveInvalida):
        seguridad.guardar_clave(tmp, "corta")


def test_demasiados_intentos(entorno):
    tmp, cliente = entorno
    seguridad.guardar_clave(tmp, CLAVE)
    remoto = cliente(REMOTO)
    for _ in range(5):
        assert remoto.post("/api/sesion", json={"clave": "mala"}).status_code == 401
    assert remoto.post("/api/sesion", json={"clave": CLAVE}).status_code == 429


@pytest.mark.parametrize("cabeceras", [
    {"origin": "https://otro.red.ts.net"}, {"origin": "https://mi-pc.red.ts.net"},  # Audix, otro puerto
    {"sec-fetch-site": "cross-site"}])
def test_otro_sitio_no_puede_cambiar_nada(entorno, cabeceras):
    remoto = _dentro(entorno)
    assert remoto.post("/api/pausar", headers=cabeceras).status_code == 403


def test_el_propio_origen_si(entorno):
    remoto = _dentro(entorno)
    assert remoto.post("/api/pausar", headers={"origin": REMOTO}).status_code == 200


def test_archivo_demasiado_grande(entorno, monkeypatch):
    monkeypatch.setattr(api, "CUERPO_MAXIMO", 10)
    _, cliente = entorno
    r = cliente(LOCAL).post("/api/libros", files={"archivo": ("x.pdf", b"x" * 50)})
    assert r.status_code == 413


def test_abrir_carpeta_solo_en_la_pc(entorno, monkeypatch):
    tmp, cliente = entorno
    abiertas = []
    monkeypatch.setattr(api.os, "startfile", abiertas.append, raising=False)
    from podgen import proyecto
    libro = proyecto.crear(tmp, "L", "", [("c", "t")]).name
    assert _dentro(entorno).post(f"/api/libros/{libro}/abrir").status_code == 403
    assert cliente(LOCAL).post(f"/api/libros/{libro}/abrir").status_code == 200
    assert abiertas == [tmp / libro]


@pytest.mark.parametrize("ruta,tipo", [
    ("/app.js", "text/javascript"), ("/styles.css", "text/css"),
    ("/manifest.webmanifest", "application/manifest+json"), ("/icons/icon-192.png", "image/png")])
def test_los_tipos_no_dependen_del_registro_de_windows(tmp_path, ruta, tipo):
    # Hay programas que dejan ".js" como texto en el registro; con nosniff no se ejecutaría.
    mimetypes.add_type("text/plain", ruta[ruta.rindex("."):])
    app = api.crear_app(config.cargar(tmp_path), None)
    r = TestClient(app, base_url=LOCAL).get(ruta)
    assert r.headers["content-type"].startswith(tipo)


def test_cabeceras_de_seguridad(entorno):
    _, cliente = entorno
    r = cliente(LOCAL).get("/")
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert cliente(LOCAL).get("/api/libros").headers["cache-control"] == "private, no-cache"
