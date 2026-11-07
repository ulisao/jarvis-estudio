import json
import logging
from decimal import Decimal

import anthropic
import httpx
import pytest
import respx

from apps.llm.client import AnthropicLLMClient, LLMNotConfigured
from core import costs
from core.contracts import conformance
from core.contracts.ports import BudgetExceeded
from core.costs.models import ApiCost

from core.contracts.fakes import minimal_guion

from .conftest import FakeSDK, make_message
from .test_marketing import IDEA_A, IDEA_B, make_tool_message
from .test_landing import LANDING_OK


def gastar(usd):
    costs.track("vapi", "gasto previo de test", usd)


# --- complete ---------------------------------------------------------------


def test_complete_haiku_devuelve_texto_y_registra_costo_real(db):
    sdk = FakeSDK(make_message("Hola Ulises", input_tokens=1200, output_tokens=80))
    out = AnthropicLLMClient(client=sdk).complete("Decí hola")
    assert out == "Hola Ulises"
    call = sdk.calls[0]
    assert call["model"] == "claude-haiku-4-5"
    assert call["max_tokens"] == 1024
    assert call["messages"] == [{"role": "user", "content": "Decí hola"}]
    assert "system" not in call
    cost = ApiCost.objects.get()
    assert cost.proveedor == "anthropic"
    assert cost.concepto == "complete"
    assert cost.usd == Decimal("0.001600")
    assert cost.metadata == {
        "input_tokens": 1200,
        "output_tokens": 80,
        "cache_write": 0,
        "cache_read": 0,
        "modelo": "haiku",
        "model_id": "claude-haiku-4-5",
    }


def test_complete_sonnet_usa_precio_sonnet(db):
    sdk = FakeSDK(make_message(model="claude-sonnet-5", input_tokens=1200, output_tokens=80))
    AnthropicLLMClient(client=sdk).complete("x", model="sonnet", max_tokens=200, concepto="prueba")
    assert sdk.calls[0]["model"] == "claude-sonnet-5"
    assert sdk.calls[0]["max_tokens"] == 200
    cost = ApiCost.objects.get()
    assert cost.usd == Decimal("0.003200")
    assert cost.concepto == "prueba"
    assert cost.metadata["modelo"] == "sonnet"


def test_system_se_manda_con_cache_control_y_se_cobra_la_cache(db):
    sdk = FakeSDK(make_message(input_tokens=100, output_tokens=50, cache_write=2000, cache_read=10000))
    AnthropicLLMClient(client=sdk).complete("x", system="Sos Jarvis.")
    assert sdk.calls[0]["system"] == [
        {"type": "text", "text": "Sos Jarvis.", "cache_control": {"type": "ephemeral"}}
    ]
    cost = ApiCost.objects.get()
    assert cost.usd == Decimal("0.003850")
    assert (cost.metadata["cache_write"], cost.metadata["cache_read"]) == (2000, 10000)


def test_track_usage_batch_a_mitad(db):
    usd = AnthropicLLMClient.track_usage(
        "sonnet", "score_leads", {"input_tokens": 1200, "output_tokens": 80}, batch=True
    )
    assert usd == Decimal("0.001600")
    cost = ApiCost.objects.get()
    assert cost.usd == usd and cost.metadata["batch"] is True


# --- presupuesto --------------------------------------------------------------


def test_allow_se_consulta_con_estimado_antes_de_llamar(db, monkeypatch):
    seen = []
    monkeypatch.setattr(costs, "allow", lambda key, est: seen.append((key, est)) or True)
    sdk = FakeSDK()
    AnthropicLLMClient(client=sdk).complete("a" * 300, max_tokens=100)
    assert len(seen) == 1
    key, est = seen[0]
    assert key == "anthropic:haiku"
    # 300 chars -> >=100 tokens in, 100 out: >= 100/M + 500/M
    assert est >= Decimal("0.000600")


def test_sonnet_sin_presupuesto_cae_a_haiku_y_loguea(db, caplog):
    gastar("9")  # techo de Sonnet (9) alcanzado; Haiku sigue hasta 10
    sdk = FakeSDK(make_message(input_tokens=1200, output_tokens=80))
    with caplog.at_level(logging.WARNING, logger="apps.llm.client"):
        out = AnthropicLLMClient(client=sdk).complete("x", model="sonnet", max_tokens=100)
    assert out == "hola"
    assert sdk.calls[0]["model"] == "claude-haiku-4-5"
    assert "Haiku" in caplog.text and "Sonnet" in caplog.text
    cost = ApiCost.objects.get(concepto="complete")
    assert cost.usd == Decimal("0.001600")  # precio Haiku
    assert cost.metadata["modelo"] == "haiku"
    assert cost.metadata["solicitado"] == "sonnet"


def test_haiku_sin_presupuesto_lanza_budget_exceeded_sin_llamar(db):
    gastar("10")
    sdk = FakeSDK()
    llm = AnthropicLLMClient(client=sdk)
    with pytest.raises(BudgetExceeded):
        llm.complete("x")
    with pytest.raises(BudgetExceeded):
        llm.complete("x", model="sonnet")
    assert sdk.calls == []
    assert ApiCost.objects.count() == 1  # solo el gasto previo


def test_error_de_api_no_registra_costo(db):
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    sdk = FakeSDK(error=anthropic.APIConnectionError(request=request))
    with pytest.raises(anthropic.APIConnectionError):
        AnthropicLLMClient(client=sdk).complete("x")
    assert ApiCost.objects.count() == 0


def test_modelo_desconocido(db):
    with pytest.raises(ValueError):
        AnthropicLLMClient(client=FakeSDK()).complete("x", model="opus")


def test_sin_api_key_no_crea_cliente(db, settings):
    settings.ANTHROPIC_API_KEY = ""
    with pytest.raises(LLMNotConfigured):
        AnthropicLLMClient().complete("x")
    assert ApiCost.objects.count() == 0


# --- HTTP real del SDK, mockeado con respx --------------------------------------

API = "https://api.anthropic.com/v1/messages"


def _body(**usage):
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-haiku-4-5",
        "content": [{"type": "text", "text": "listo"}],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 4, **usage},
    }


@pytest.fixture
def api():
    """Cualquier request no mockeado falla (sin red real)."""
    with respx.mock(assert_all_mocked=True) as mock:
        yield mock


def test_sdk_por_http_con_settings(db, settings, api):
    settings.ANTHROPIC_API_KEY = "sk-ant-test-no-real"
    route = api.post(API).mock(
        return_value=httpx.Response(200, json=_body(cache_read_input_tokens=1000))
    )
    out = AnthropicLLMClient().complete("hola", system="fijo", max_tokens=50)
    assert out == "listo"
    req = route.calls.last.request
    assert req.headers["x-api-key"] == "sk-ant-test-no-real"
    body = json.loads(req.content)
    assert body["model"] == "claude-haiku-4-5"
    assert body["system"][0]["cache_control"] == {"type": "ephemeral"}
    # 10*1 + 4*5 + 1000*0.1 = 130 / M
    assert ApiCost.objects.get().usd == Decimal("0.000130")


def test_sdk_manda_workspace_si_esta_configurado(db, settings, api):
    # Las claves de usuario (sk-ant-usr-...) no están atadas a un workspace.
    settings.ANTHROPIC_API_KEY = "sk-ant-usr-test-no-real"
    settings.ANTHROPIC_WORKSPACE_ID = "wrkspc_test"
    route = api.post(API).mock(return_value=httpx.Response(200, json=_body()))
    AnthropicLLMClient().complete("hola")
    assert route.calls.last.request.headers["anthropic-workspace-id"] == "wrkspc_test"


def test_sdk_reintenta_a_lo_sumo_una_vez(db, settings, api):
    # Cada reintento de un request que ya llegó se puede cobrar: como mucho uno.
    settings.ANTHROPIC_API_KEY = "sk-ant-test-no-real"
    assert AnthropicLLMClient().sdk.max_retries == 1
    route = api.post(API).mock(return_value=httpx.Response(529, json={"type": "error", "error": {"type": "overloaded_error", "message": "x"}}))
    with pytest.raises(Exception):
        AnthropicLLMClient().complete("hola")
    assert route.call_count == 2  # el intento + un reintento


def test_sdk_con_timeout_de_120_y_10_para_conectar(db, settings):
    settings.ANTHROPIC_API_KEY = "sk-ant-test-no-real"
    timeout = AnthropicLLMClient().sdk.timeout
    assert (timeout.read, timeout.connect) == (120.0, 10.0)


def test_sdk_sin_workspace_no_manda_el_header(db, settings, api):
    settings.ANTHROPIC_API_KEY = "sk-ant-test-no-real"
    settings.ANTHROPIC_WORKSPACE_ID = ""
    route = api.post(API).mock(return_value=httpx.Response(200, json=_body()))
    AnthropicLLMClient().complete("hola")
    assert "anthropic-workspace-id" not in route.calls.last.request.headers


def test_error_http_no_registra_costo(db, api):
    api.post(API).mock(
        return_value=httpx.Response(
            400, json={"type": "error", "error": {"type": "invalid_request_error", "message": "x"}}
        )
    )
    llm = AnthropicLLMClient(client=anthropic.Anthropic(api_key="sk-ant-test", max_retries=0))
    with pytest.raises(anthropic.BadRequestError):
        llm.complete("x")
    assert ApiCost.objects.count() == 0


# --- conformidad -------------------------------------------------------------

@pytest.mark.parametrize("check", [pytest.param(c, id=c.__name__) for c in conformance.LLM_CLIENT_CHECKS])
def test_conformidad(llm, sdk, check):
    if check is conformance.check_llm_generate_content:
        # el fake por defecto contesta "hola": acá, un JSON como el que pide el prompt
        sdk.queue.append(make_message(json.dumps({"nombre": "Ferretería"}), model="claude-sonnet-5"))
    if check is conformance.check_llm_analyze_brand:
        sdk.queue.append(make_message(json.dumps({"paleta": ["#1A2B3C"], "estilo_fotos": "cálido", "tono": "cercano"})))
    if check is conformance.check_llm_generate_landing_html:
        sdk.queue.append(make_message(LANDING_OK, model="claude-sonnet-5"))
    if check is conformance.check_llm_generate_work_plan:
        sdk.queue.append(make_message("# Plan\n\n## Resumen de la consulta\n\nok", model="claude-sonnet-5"))
    if check is conformance.check_llm_generate_guion:
        sdk.queue.append(make_tool_message(minimal_guion(), model="claude-sonnet-5"))
    if check is conformance.check_llm_proponer_ideas:
        sdk.queue.append(make_tool_message({"ideas": [IDEA_A, IDEA_B]}, name="ideas_pieza"))
    check(llm)


def test_registry_puede_instanciarlo_sin_argumentos(settings):
    from core.contracts.registry import get_llm_client, reset

    settings.JARVIS_PORTS = {"llm_client": "apps.llm.client.AnthropicLLMClient"}
    reset()
    try:
        assert isinstance(get_llm_client(), AnthropicLLMClient)
    finally:
        reset()
