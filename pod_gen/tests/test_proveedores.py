import json
from types import SimpleNamespace

import httpx
import pytest
from google.genai import errors

from podgen import config
from podgen.proveedores import base
from podgen.proveedores.experiential import Experiential
from podgen.proveedores.gemini import Gemini
from podgen.proveedores.ollama import Ollama


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "clave-secreta")
    return config.cargar(tmp_path)


def _gemini(cfg, resultado):
    llamadas = []

    def generate_content(**kw):
        llamadas.append(kw)
        if isinstance(resultado, Exception):
            raise resultado
        return resultado

    cliente = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    return Gemini(cfg, cliente=cliente), llamadas


def _error(codigo, detalles=None):
    cuerpo = {"error": {"code": codigo, "message": "fallo clave-secreta", "status": "X"}}
    if detalles:
        cuerpo["error"]["details"] = detalles
    return errors.APIError(codigo, cuerpo)


def _respuesta(texto="ok", fin="STOP"):
    return SimpleNamespace(text=texto, candidates=[SimpleNamespace(finish_reason=fin)])


def test_gemini_responde_y_pide_json(cfg):
    g, llamadas = _gemini(cfg, _respuesta('{"a":1}'))
    assert g.generar("reglas", "texto", {"type": "object"}) == '{"a":1}'
    conf = llamadas[0]["config"]
    assert conf["system_instruction"] == "reglas"
    assert conf["response_mime_type"] == "application/json"
    assert conf["response_json_schema"] == {"type": "object"}
    assert g.nombre == "gemini:gemini-3.8-flash" and g.max_caracteres == 100_000


@pytest.mark.parametrize("codigo", [429, 500, 503])
def test_gemini_429_es_cupo(cfg, codigo):
    g, _ = _gemini(cfg, _error(codigo))
    with pytest.raises(base.CupoAgotado) as e:
        g.generar("i", "t")
    assert e.value.reintentar_en == 900


def test_gemini_respeta_retraso_sugerido(cfg):
    g, _ = _gemini(cfg, _error(429, [{"retryDelay": "42s"}]))
    with pytest.raises(base.CupoAgotado) as e:
        g.generar("i", "t")
    assert e.value.reintentar_en == 42


@pytest.mark.parametrize("codigo", [400, 401, 403, 404])
def test_gemini_clave_invalida_es_fatal(cfg, codigo):
    g, _ = _gemini(cfg, _error(codigo))
    with pytest.raises(base.ErrorProveedor) as e:
        g.generar("i", "t")
    assert "clave-secreta" not in str(e.value)


def test_gemini_sin_red(cfg):
    g, _ = _gemini(cfg, httpx.ConnectError("sin red"))
    with pytest.raises(base.CupoAgotado) as e:
        g.generar("i", "t")
    assert e.value.reintentar_en == 60


def test_gemini_cortada(cfg):
    g, _ = _gemini(cfg, _respuesta(fin="MAX_TOKENS"))
    with pytest.raises(base.RespuestaCortada):
        g.generar("i", "t")


def test_gemini_sin_clave(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(base.ErrorProveedor, match="GEMINI_API_KEY"):
        Gemini(config.cargar(tmp_path)).generar("i", "t")


def _ollama(cfg, manejador):
    return Ollama(cfg, http=httpx.Client(base_url=cfg.ollama_url, transport=httpx.MockTransport(manejador)))


def test_ollama_envia_num_ctx(cfg):
    vistos = []

    def manejar(pedido):
        import json
        vistos.append(json.loads(pedido.content))
        return httpx.Response(200, json={"message": {"content": "hola"}, "done_reason": "stop",
                                         "prompt_eval_count": 10})

    o = _ollama(cfg, manejar)
    assert o.generar("i", "t", {"type": "object"}) == "hola"
    assert vistos[0]["options"]["num_ctx"] == 8192
    assert vistos[0]["stream"] is False and vistos[0]["format"] == {"type": "object"}
    assert o.max_caracteres == 12_000


@pytest.mark.parametrize("extra", [{"done_reason": "length"}, {"prompt_eval_count": 8180}])
def test_ollama_recorte_detectado(cfg, extra):
    cuerpo = {"message": {"content": "x"}, "done_reason": "stop", "prompt_eval_count": 1, **extra}
    with pytest.raises(base.RespuestaCortada):
        _ollama(cfg, lambda p: httpx.Response(200, json=cuerpo)).generar("i", "t")


def test_ollama_apagado(cfg):
    def manejar(pedido):
        raise httpx.ConnectError("no", request=pedido)

    with pytest.raises(base.ErrorProveedor, match="Ollama"):
        _ollama(cfg, manejar).generar("i", "t")


def test_ollama_sin_modelo(cfg):
    o = _ollama(cfg, lambda p: httpx.Response(404, json={"error": "model not found"}))
    with pytest.raises(base.ErrorProveedor, match="ollama pull qwen2.5:7b"):
        o.generar("i", "t")


def test_gemini_tiene_tiempo_limite(cfg, monkeypatch):
    from podgen.proveedores import gemini

    creados = []

    def cliente(**kw):
        creados.append(kw)
        return SimpleNamespace(models=SimpleNamespace(generate_content=lambda **k: _respuesta()))

    monkeypatch.setattr(gemini.genai, "Client", cliente)
    Gemini(cfg).generar("i", "t")
    assert creados[0]["http_options"].timeout == 300_000


@pytest.mark.parametrize("detalles", [
    [{"violations": [{"quotaId": "FreeTier", "quotaValue": "0"}]}],
    [{"description": "Quota exceeded for metric: x, limit: 0, model: y"}],
])
def test_gemini_modelo_sin_cupo_gratuito_es_fatal(cfg, detalles):
    g, _ = _gemini(cfg, _error(429, detalles))
    with pytest.raises(base.ErrorProveedor, match="GEMINI_MODEL"):
        g.generar("i", "t")


def _experiential(tmp_path, monkeypatch, manejador):
    monkeypatch.setenv("EXPERIENTIAL_API_KEY", "xpl-secreta")
    http = httpx.Client(base_url="https://api.experientiallabs.ai/v1",
                        transport=httpx.MockTransport(manejador))
    return Experiential(config.cargar(tmp_path), "modelo:free", http=http)


def _chat(contenido="ok", fin="stop"):
    return httpx.Response(200, json={"choices": [{"message": {"content": contenido},
                                                  "finish_reason": fin}]})


def test_experiential_envia_clave_mensajes_y_esquema(tmp_path, monkeypatch):
    vistos = []

    def manejar(pedido):
        vistos.append((str(pedido.url), pedido.headers["authorization"], json.loads(pedido.content)))
        return _chat('{"a":1}')

    e = _experiential(tmp_path, monkeypatch, manejar)
    assert e.generar("reglas", "texto", {"type": "object"}) == '{"a":1}'
    url, autorizacion, cuerpo = vistos[0]
    assert url == "https://api.experientiallabs.ai/v1/chat/completions"
    assert autorizacion == "Bearer xpl-secreta"
    assert cuerpo["model"] == "modelo:free" and cuerpo["max_tokens"] == 32_000
    assert cuerpo["messages"] == [{"role": "system", "content": "reglas"},
                                  {"role": "user", "content": "texto"}]
    assert cuerpo["response_format"] == {
        "type": "json_schema", "json_schema": {"name": "respuesta", "schema": {"type": "object"}}}
    e.generar("reglas", "texto")
    assert "response_format" not in vistos[1][2]
    assert e.nombre == "experiential:modelo:free" and e.max_caracteres == 100_000


@pytest.mark.parametrize("estado, codigo, cabeceras, espera", [
    (429, "rate_limit_exceeded", {"retry-after": "12"}, 12),
    (429, "rate_limit_exceeded", {}, 60),
    (429, "admission_capacity_exceeded", {}, 60),
    (429, "free_limit_reached", {}, 900),
    (429, "free_limit_reached", {"retry-after": "36000"}, 36000),
    (429, "insufficient_quota", {}, 900),
    (503, "gateway_unavailable", {}, 30),
    (502, "all_routes_failed", {"retry-after": "pronto"}, 30),
])
def test_experiential_limites_y_caidas_son_cupo(tmp_path, monkeypatch, estado, codigo, cabeceras, espera):
    respuesta = httpx.Response(estado, headers=cabeceras, json={"error": {"code": codigo}})
    with pytest.raises(base.CupoAgotado) as e:
        _experiential(tmp_path, monkeypatch, lambda p: respuesta).generar("i", "t")
    assert e.value.reintentar_en == espera
    assert codigo in str(e.value)


@pytest.mark.parametrize("respuesta", [
    httpx.Response(401, json={"error": {"code": "invalid_key", "message": "mala xpl-secreta"}}),
    httpx.Response(402, json={"error": {"code": "card_required", "message": "verificá"}}),
    httpx.Response(403, text="<html>prohibido</html>"),
])
def test_experiential_rechazo_es_fatal_y_no_muestra_la_clave(tmp_path, monkeypatch, respuesta):
    with pytest.raises(base.ErrorProveedor) as e:
        _experiential(tmp_path, monkeypatch, lambda p: respuesta).generar("i", "t")
    assert str(respuesta.status_code) in str(e.value) and "xpl-secreta" not in str(e.value)


def test_experiential_sin_red(tmp_path, monkeypatch):
    def manejar(pedido):
        raise httpx.ConnectError("no", request=pedido)

    with pytest.raises(base.CupoAgotado) as e:
        _experiential(tmp_path, monkeypatch, manejar).generar("i", "t")
    assert e.value.reintentar_en == 60


def test_experiential_cortada(tmp_path, monkeypatch):
    with pytest.raises(base.RespuestaCortada):
        _experiential(tmp_path, monkeypatch, lambda p: _chat("a medias", "length")).generar("i", "t")


@pytest.mark.parametrize("respuesta", [
    _chat(None), _chat(""), httpx.Response(200, json={}), httpx.Response(200, text="no es json")])
def test_experiential_respuesta_inservible(tmp_path, monkeypatch, respuesta):
    with pytest.raises(base.ErrorProveedor, match="vacía"):
        _experiential(tmp_path, monkeypatch, lambda p: respuesta).generar("i", "t")


def test_experiential_sin_clave(tmp_path, monkeypatch):
    monkeypatch.delenv("EXPERIENTIAL_API_KEY", raising=False)
    with pytest.raises(base.ErrorProveedor, match="EXPERIENTIAL_API_KEY"):
        Experiential(config.cargar(tmp_path), "m").generar("i", "t")
