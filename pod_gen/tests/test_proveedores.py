from types import SimpleNamespace

import httpx
import pytest
from google.genai import errors

from podgen import config
from podgen.proveedores import base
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
