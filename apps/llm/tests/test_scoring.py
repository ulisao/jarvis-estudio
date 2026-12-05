"""1.I2: puntuación de leads por Batch API.

Las "respuestas grabadas" de `fixtures/score_batch/` tienen el formato real de la
API (objeto `message_batch` y JSONL de resultados). No salen de una corrida real:
se armaron a mano, coherentes con `prompts/score_lead.md` (ver docs/decisiones.md).
Los tests HTTP usan el SDK real contra respx, sin red.
"""

import json
import logging
from decimal import Decimal
from pathlib import Path

import anthropic
import httpx
import pytest
import respx

from apps.llm import scoring
from apps.llm.client import AnthropicLLMClient
from apps.llm.pricing import TokenUsage, cost_usd
from core import costs
from core.contracts.ports import BatchNotReady, BudgetExceeded
from core.contracts.types import Lead, LeadScore, ServiceKind
from core.costs.models import ApiCost

from .conftest import FakeSDK

FIX = Path(__file__).parent / "fixtures" / "score_batch"
BATCHES = "https://api.anthropic.com/v1/messages/batches"
BATCH_ID = "msgbatch_01JarvisScoreTest0000000001"


def fixture_json(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def fixture_leads():
    return [Lead(**row) for row in fixture_json("leads.json")]


@pytest.fixture
def api():
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as mock:
        yield mock


@pytest.fixture
def http_llm():
    return AnthropicLLMClient(client=anthropic.Anthropic(api_key="sk-ant-test-no-real", max_retries=0))


def mock_batch(api, results_file, *, status_file="batch_ended.json"):
    create = api.post(BATCHES).mock(return_value=httpx.Response(200, json=fixture_json("batch_created.json")))
    retrieve = api.get(f"{BATCHES}/{BATCH_ID}").mock(return_value=httpx.Response(200, json=fixture_json(status_file)))
    results = api.get(f"{BATCHES}/{BATCH_ID}/results").mock(
        return_value=httpx.Response(200, content=(FIX / results_file).read_bytes())
    )
    return create, retrieve, results


# --- prompt ---------------------------------------------------------------------


def test_prompt_versionado_sin_encabezado_en_el_texto():
    prompt = scoring.load_prompt()
    assert prompt.version == 5
    assert not prompt.text.startswith("---") and "version:" not in prompt.text
    for criterio in ("Sin web", "franquicia", "Pocas reseñas", "landing", "bot_whatsapp", "recepcionista", "ninguno"):
        assert criterio in prompt.text


def test_prompt_v2_usa_las_claves_de_web_check_de_1d3():
    text = scoring.load_prompt().text
    for key in (
        "exists", "url", "final_url", "status", "https", "redirected_to_https", "viewport",
        "response_ms", "whatsapp_link", "footer_year", "social_profile", "error", "checked_at",
    ):
        assert f"`{key}`" in text or f'"{key}"' in text, key
    for error in ("timeout", "dns", "ssl", "connection", "http_5xx", "invalid_url"):
        assert f'"{error}"' in text, error
    for red in ("facebook", "instagram", "linktree", "whatsapp", "tiktok"):
        assert f'"{red}"' in text, red
    assert "`whatsapp`" not in text  # clave vieja de v1


def test_prompt_v3_regla_de_exclusion_antes_de_sin_web():
    text = scoring.load_prompt().text
    exclusion = text.index("Exclusiones")
    assert exclusion < text.index("**Sin web, solo red social**")
    assert "prioridad" in text[exclusion:text.index("**Sin web, solo red social**")].lower()
    for ejemplo in (
        "Pampero", "Grimoldi", "Mostaza", "Havanna", "Lucciano's", "Dean & Dennys",  # marcas
        "Natura", "Avon", "Herbalife", "Tupperware", "Essen", "Just",  # venta directa
        "clubes", "mutuales", "sociedades", "cooperativas", "colegios profesionales",
        "escuelas", "iglesias", "terminales", "hospitales",
        "no es un comercio",
    ):
        assert ejemplo in text, ejemplo
    assert "0–20" in text and "pocas reseñas" in text.lower()


def test_prompt_v3_pide_desempate_y_trae_ejemplos_calibrados():
    text = scoring.load_prompt().text
    for clave in ("Desempate", "no uses siempre el mismo número", "Ejemplos"):
        assert clave in text, clave
    assert text.count("Ejemplo ") >= 3
    # el contrato de salida no cambia
    assert '{"score": <entero de 0 a 100>, "motivo"' in text
    assert '"servicio_sugerido": "<landing | bot_whatsapp | recepcionista | ninguno>"' in text


def test_prompt_sin_encabezado_falla(tmp_path, monkeypatch):
    (tmp_path / "roto.md").write_text("sin encabezado", encoding="utf-8")
    monkeypatch.setattr(scoring, "PROMPTS_DIR", tmp_path)
    with pytest.raises(ValueError, match="encabezado"):
        scoring.load_prompt("roto")


# --- payload y parseo -----------------------------------------------------------


def test_payload_sin_datos_personales_y_web_check():
    lead = fixture_leads()[0]
    payload = scoring.lead_payload(lead)
    assert set(payload) == {"nombre", "rubro", "localidad", "rating", "cantidad_resenas", "types", "web_check"}
    assert payload["web_check"] == lead.web_check
    assert payload["web_check"]["exists"] is False
    assert payload["cantidad_resenas"] == 23
    assert "03472" not in scoring.lead_message(lead)


def test_payload_sin_web_check():
    assert scoring.lead_payload(Lead(id=1, nombre="x"))["web_check"] == {"exists": False}
    assert scoring.lead_payload(Lead(id=1, nombre="x", web="http://x.com"))["web_check"] == {
        "exists": True,
        "chequeada": False,
    }


@pytest.mark.parametrize(
    "text",
    [
        '{"score": 70, "motivo": "Sin web", "servicio_sugerido": "landing"}',
        '```json\n{"score": 70, "motivo": "Sin web", "servicio_sugerido": "landing"}\n```',
        'Respuesta: {"score": 70, "motivo": "Sin web", "servicio_sugerido": "landing", "extra": 1} listo',
    ],
)
def test_parse_tolerante(text):
    assert scoring.parse_score(7, text) == LeadScore(7, 70, "Sin web", ServiceKind.LANDING)


@pytest.mark.parametrize(
    "text",
    [
        '{"score": 70, "motivo": "Sin web"',
        '{"score": 150, "motivo": "x", "servicio_sugerido": "landing"}',
        '{"score": -1, "motivo": "x", "servicio_sugerido": "landing"}',
        '{"score": "70", "motivo": "x", "servicio_sugerido": "landing"}',
        '{"score": 70.5, "motivo": "x", "servicio_sugerido": "landing"}',
        '{"score": true, "motivo": "x", "servicio_sugerido": "landing"}',
        '{"score": 70, "motivo": "", "servicio_sugerido": "landing"}',
        '{"score": 70, "motivo": "x", "servicio_sugerido": "app"}',
        '{"score": 70, "servicio_sugerido": "landing"}',
        "[1, 2]",
        "no sé",
        "",
    ],
)
def test_parse_invalido(text):
    with pytest.raises(scoring.InvalidScore):
        scoring.parse_score(7, text)


def test_motivo_queda_en_una_linea():
    out = scoring.parse_score(7, '{"score": 5, "motivo": "a\\n  b", "servicio_sugerido": "ninguno"}')
    assert out.motivo == "a b"


# --- score_leads_batch ----------------------------------------------------------


def test_score_leads_batch_arma_un_request_por_lead(db, api, http_llm):
    create, _, _ = mock_batch(api, "results.jsonl")
    leads = fixture_leads()
    assert http_llm.score_leads_batch(leads) == BATCH_ID
    body = json.loads(create.calls.last.request.content)
    reqs = body["requests"]
    assert [r["custom_id"] for r in reqs] == [f"lead-{lead.id}" for lead in leads]
    prompt = scoring.load_prompt()
    for req, lead in zip(reqs, leads):
        params = req["params"]
        assert params["model"] == "claude-haiku-4-5"
        assert params["max_tokens"] == scoring.SCORE_MAX_TOKENS
        assert params["system"] == [{"type": "text", "text": prompt.text, "cache_control": {"type": "ephemeral"}}]
        user = json.loads(params["messages"][0]["content"])
        assert user == scoring.lead_payload(lead)
    assert ApiCost.objects.count() == 0  # el costo se registra al cobrar


def test_score_leads_batch_consulta_presupuesto_con_estimado_batch(db, monkeypatch):
    seen = []
    monkeypatch.setattr(costs, "allow", lambda key, est: seen.append((key, est)) or True)
    AnthropicLLMClient(client=FakeSDK()).score_leads_batch(fixture_leads())
    [(key, est)] = seen
    assert key == "anthropic:haiku"
    prompt = scoring.load_prompt()
    tokens = [scoring.lead_message(lead) for lead in fixture_leads()]
    from apps.llm.tokens import estimate_cost_usd

    assert est == estimate_cost_usd("haiku", tokens, max_tokens=scoring.SCORE_MAX_TOKENS, system=prompt.text, batch=True)
    assert est < Decimal("0.05")


def test_score_leads_batch_sin_presupuesto_no_llama(db):
    costs.track("vapi", "gasto previo", "10")
    sdk = FakeSDK()
    with pytest.raises(BudgetExceeded):
        AnthropicLLMClient(client=sdk).score_leads_batch(fixture_leads())
    assert sdk.messages.batches.created == {}


def test_score_leads_batch_vacio_y_duplicados(db):
    sdk = FakeSDK()
    llm = AnthropicLLMClient(client=sdk)
    with pytest.raises(ValueError):
        llm.score_leads_batch([])
    lead = Lead(id=5, nombre="x")
    batch_id = llm.score_leads_batch([lead, lead])
    assert [r["custom_id"] for r in sdk.messages.batches.created[batch_id]] == ["lead-5"]


# --- collect_batch con respuestas grabadas ----------------------------------------


def test_collect_batch_no_terminado_lanza_batch_not_ready(db, api, http_llm):
    _, _, results = mock_batch(api, "results.jsonl", status_file="batch_created.json")
    with pytest.raises(BatchNotReady):
        http_llm.collect_batch(BATCH_ID)
    assert not results.called
    assert ApiCost.objects.count() == 0


def test_10_leads_de_fixture_dan_json_valido(db, api, http_llm):
    mock_batch(api, "results.jsonl")
    leads = fixture_leads()
    batch_id = http_llm.score_leads_batch(leads)
    scores = http_llm.collect_batch(batch_id)
    assert len(scores) == 10
    assert {s.lead_id for s in scores} == {lead.id for lead in leads}
    for s in scores:
        assert isinstance(s, LeadScore)
        assert 0 <= s.score <= 100
        assert s.motivo and "\n" not in s.motivo and len(s.motivo) <= scoring.MOTIVO_MAX
        assert isinstance(s.servicio_sugerido, ServiceKind)


def test_sin_web_puntua_mas_que_web_moderna(db, api, http_llm):
    mock_batch(api, "results.jsonl")
    by_id = {s.lead_id: s for s in http_llm.collect_batch(BATCH_ID)}
    leads = {lead.id: lead for lead in fixture_leads()}
    sin_web, moderna = 101, 103
    assert leads[sin_web].web_check["exists"] is False
    assert leads[moderna].web_check["https"] and leads[moderna].web_check["viewport"]
    assert by_id[sin_web].score > by_id[moderna].score
    assert by_id[sin_web].servicio_sugerido == ServiceKind.LANDING
    # perfil de red social = sin web propia: puntúa alto
    assert leads[108].web_check["social_profile"] == "instagram"
    assert by_id[108].score > by_id[moderna].score and by_id[108].servicio_sugerido == ServiceKind.LANDING
    # cadena / franquicia puntúa bajo aunque no tenga web propia
    assert by_id[109].score < 30 and by_id[104].score < 30


def test_collect_batch_registra_costo_batch_una_sola_vez(db, api, http_llm):
    mock_batch(api, "results.jsonl")
    http_llm.collect_batch(BATCH_ID)
    lines = [json.loads(line) for line in (FIX / "results.jsonl").read_text().splitlines()]
    total = TokenUsage(
        input_tokens=sum(r["result"]["message"]["usage"]["input_tokens"] for r in lines),
        output_tokens=sum(r["result"]["message"]["usage"]["output_tokens"] for r in lines),
    )
    cost = ApiCost.objects.get()
    assert cost.concepto == "score_leads"
    assert cost.usd == cost_usd("haiku", total, batch=True)
    assert cost.metadata["batch"] is True
    assert cost.metadata["batch_id"] == BATCH_ID
    assert cost.metadata["respuestas"] == 10
    assert cost.metadata["prompt_version"] == 5
    assert cost.metadata["input_tokens"] == total.input_tokens
    # segunda cobranza (reintento de 1.I3): mismos scores, sin duplicar el costo
    assert len(http_llm.collect_batch(BATCH_ID)) == 10
    assert ApiCost.objects.count() == 1


def test_collect_batch_descarta_invalidos_y_loguea(db, api, http_llm, caplog):
    mock_batch(api, "results_invalid.jsonl")
    with caplog.at_level(logging.INFO, logger="apps.llm.client"):
        scores = http_llm.collect_batch(BATCH_ID)
    assert [(s.lead_id, s.score) for s in scores] == [(201, 75), (212, 64)]
    assert scores[1].motivo == "Web vieja sin WhatsApp"
    for cid in ("lead-202", "lead-203", "lead-204", "lead-205", "lead-206", "lead-207", "lead-208", "lead-209", "lead-210", "otra-cosa"):
        assert cid in caplog.text
    assert "2 scores válidos, 10 descartados" in caplog.text
    assert "max_tokens: field required" in caplog.text  # detalle del errored
    # se pagan los tokens de todos los succeeded (válidos o no), no los errored/expired/canceled
    cost = ApiCost.objects.get()
    assert cost.metadata["respuestas"] == 9
    assert cost.metadata["input_tokens"] == 9 * 180


def test_collect_batch_todo_errored_no_registra_costo(db):
    sdk = FakeSDK()
    sdk.messages.batches.pending_polls = 0
    llm = AnthropicLLMClient(client=sdk)
    batch_id = llm.score_leads_batch([Lead(id=1, nombre="x")])
    sdk.messages.batches.results = lambda _id: []
    assert llm.collect_batch(batch_id) == []
    assert ApiCost.objects.count() == 0


def test_flujo_con_fake_sdk_y_polls(db):
    sdk = FakeSDK()
    sdk.messages.batches.pending_polls = 2
    llm = AnthropicLLMClient(client=sdk)
    batch_id = llm.score_leads_batch(fixture_leads())
    for _ in range(2):
        with pytest.raises(BatchNotReady):
            llm.collect_batch(batch_id)
    scores = {s.lead_id: s for s in llm.collect_batch(batch_id)}
    assert len(scores) == 10
    assert scores[101].score > scores[103].score


# --- 10.I2: servicio por cómo compra el cliente -----------------------------------


def test_prompt_v4_separa_servicio_del_estado_de_la_web():
    text = scoring.load_prompt().text
    assert "### Servicio sugerido" in text
    assert "Sin web, solo red social o web rota → Servicio" not in text
    servicio = text.split("### Servicio sugerido")[1].split("## Desempate")[0]
    for rubro in ("gastronomía", "gimnasios", "peluquería", "manicura", "arquitectura", "jurídicos",
                  "inmobiliarias", "mueblerías", "boutiques", "regalería"):
        assert rubro in servicio, rubro
    assert "no recomiendes `recepcionista`" in servicio.lower()


def test_prompt_v4_ejemplos_coherentes_con_el_servicio():
    text = scoring.load_prompt().text
    ejemplo_a = text.split("Ejemplo A:")[1].split("Ejemplo B:")[0]
    assert "peluquería" in ejemplo_a and '"servicio_sugerido": "bot_whatsapp"' in ejemplo_a
    assert "mueblería" in text
    assert text.count('"servicio_sugerido": "landing"') >= 1
    assert '"servicio_sugerido": "recepcionista"' not in text


def test_prompt_v4_nota_a_medida_en_el_motivo():
    text = scoring.load_prompt().text
    assert " · A medida: " in text
    assert "400" in text


def test_motivo_acepta_hasta_400_y_con_nota_a_medida():
    assert scoring.MOTIVO_MAX == 400
    motivo = "Sin web, 4,8 con 120 reseñas · A medida: sistema de turnos y cuotas — gimnasio con socios"
    out = scoring.parse_score(7, json.dumps({"score": 80, "motivo": motivo, "servicio_sugerido": "bot_whatsapp"}))
    assert out.motivo == motivo
    with pytest.raises(scoring.InvalidScore):
        scoring.parse_score(7, json.dumps({"score": 80, "motivo": "x" * 401, "servicio_sugerido": "landing"}))
