"""1.Q — Integración Fase 1: prospección → puntuación → brief → "Contactar" → /pendientes.

Implementaciones reales en el registry y todo el HTTP externo mockeado con respx
(ver `conftest.py`). Las tareas Celery corren eager (`core.settings.test`).
"""

from __future__ import annotations

import json
from decimal import ROUND_HALF_UP, Decimal

import pytest

from apps.bot.tasks import daily_brief
from apps.leads.models import Lead as LeadModel
from apps.leads.tasks import prospect_weekly
from apps.llm.client import AnthropicLLMClient
from apps.llm.models import ScoreBatch
from apps.llm.tasks import collect_scores, score_pending
from conftest import (
    ANSWERS,
    OWNER,
    SECRET,
    owner_callback,
    owner_command,
    post_webhook,
)
from core import costs
from core.contracts import registry
from core.contracts.types import InteractionKind, LeadStatus, PlaceData
from core.costs.models import ApiCost

pytestmark = pytest.mark.django_db

RUBRO_KIOSCO = "kiosco"


def lead_by_name(nombre: str) -> LeadModel:
    return LeadModel.objects.get(nombre=nombre)


def expected_batch_haiku_usd(usages: list[dict[str, int]]) -> Decimal:
    """Precio de Batch Haiku calculado a mano: USD 1/M input, 5/M output, caché
    escritura 1,25x y lectura 0,1x del input; Batch API = 50%."""
    inp = sum(u["input_tokens"] for u in usages)
    out = sum(u["output_tokens"] for u in usages)
    cw = sum(u.get("cache_creation_input_tokens") or 0 for u in usages)
    cr = sum(u.get("cache_read_input_tokens") or 0 for u in usages)
    total = (Decimal(inp) * 1 + Decimal(out) * 5 + Decimal(cw) * Decimal("1.25") + Decimal(cr) * Decimal("0.1"))
    total = total / Decimal(1_000_000) * Decimal("0.5")
    return total.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


# --- Flujo completo -------------------------------------------------------------


def test_flujo_completo_fase1(real_ports, places_api, telegram, anthropic_api, client):
    # Implementaciones reales, no fakes.
    for port in ("lead_repository", "llm_client", "notifier"):
        assert not registry.is_fake(port)
    assert type(registry.get_llm_client()).__name__ == "AnthropicLLMClient"
    assert type(registry.get_notifier()).__name__ == "TelegramNotifier"

    # 1. Prospección semanal (1.D4): 1 Text Search + web_check de cada lead.
    summary = prospect_weekly.delay().get()
    assert summary["busquedas"] == 1 and summary["leads_nuevos"] == 3 and summary["cortado"] is None
    assert summary["chequeados"] == 3
    assert places_api.call_count == 1
    leads = {lead.nombre: lead for lead in LeadModel.objects.all()}
    assert set(leads) == set(ANSWERS)
    assert {lead.status for lead in leads.values()} == {LeadStatus.NUEVO.value}
    tornillo = leads["Ferretería El Tornillo"].web_check
    assert tornillo["exists"] is True and tornillo["status"] == 200
    assert tornillo["viewport"] is False and tornillo["footer_year"] == 2016 and tornillo["https"] is False
    assert leads["Ferretería La Tuerca"].web_check["exists"] is False
    # El resumen de la prospección salió por Telegram (silencioso, al owner).
    resumen = telegram.of("sendMessage")[-1]
    assert "Prospección semanal" in resumen["text"] and resumen["chat_id"] == OWNER
    assert resumen["disable_notification"] is True

    # 2. Puntuación (1.I3): score_pending manda el batch con los 3 leads `nuevo`.
    batch_id = score_pending.delay().get()
    assert batch_id == anthropic_api.batch_id
    assert anthropic_api.create.call_count == 1
    assert len(anthropic_api.requests) == 3
    for req in anthropic_api.requests:
        params = req["params"]
        assert params["model"] == "claude-haiku-4-5"
        assert params["system"][0]["cache_control"] == {"type": "ephemeral"}
        payload = json.loads(params["messages"][0]["content"])
        assert "telefono" not in payload and "direccion" not in payload
        # el web_check de 1.D3 llega tal cual al prompt de 1.I2
        assert payload["web_check"] == leads[payload["nombre"]].web_check
    assert ScoreBatch.objects.get().status == ScoreBatch.Status.ABIERTO

    # collect_scores: primera pasada in_progress (no cobra), segunda ended.
    assert collect_scores.delay().get() == {"cerrados": 0, "pendientes": 1, "vencidos": 0, "errores": 0}
    assert anthropic_api.results.call_count == 0
    assert not ApiCost.objects.filter(proveedor="anthropic").exists()
    assert collect_scores.delay().get() == {"cerrados": 1, "pendientes": 0, "vencidos": 0, "errores": 0}
    assert anthropic_api.results.call_count == 1
    batch = ScoreBatch.objects.get()
    assert (batch.status, batch.results_count, batch.discarded_count) == (ScoreBatch.Status.CERRADO, 3, 0)
    for nombre, answer in ANSWERS.items():
        lead = lead_by_name(nombre)
        assert lead.status == LeadStatus.SUGERIDO.value
        assert (lead.score, lead.motivo, lead.servicio_sugerido) == (
            answer["score"],
            answer["motivo"],
            answer["servicio_sugerido"],
        )
    # Una tercera pasada no hace nada (ni llama a la API).
    calls_before = len(anthropic_api.create.calls) + anthropic_api.retrieve.call_count
    assert collect_scores.delay().get()["cerrados"] == 0
    assert len(anthropic_api.create.calls) + anthropic_api.retrieve.call_count == calls_before

    # 3. ApiCost: 1 request de Places (USD 0) + 1 fila de Anthropic del batch.
    places_rows = list(ApiCost.objects.filter(proveedor="google_places"))
    assert len(places_rows) == 1
    assert places_rows[0].usd == Decimal("0") and places_rows[0].metadata["requests"] == 1
    assert places_rows[0].metadata["sku"] == "text_search_enterprise"
    anthropic_rows = list(ApiCost.objects.filter(proveedor="anthropic"))
    assert len(anthropic_rows) == 1
    row = anthropic_rows[0]
    usages = anthropic_api.usage_of_sent()
    # fixture: (1010+1030+1045) input, (52+50+44) output, sin caché
    # -> (3085*1 + 146*5) / 1e6 * 0.5 = 0.0019075 -> 0.001908
    assert expected_batch_haiku_usd(usages) == Decimal("0.001908")
    assert row.usd == Decimal("0.001908")
    assert row.concepto == "score_leads"
    assert row.metadata["modelo"] == "haiku" and row.metadata["batch"] is True
    assert row.metadata["batch_id"] == batch_id and row.metadata["respuestas"] == 3
    assert (row.metadata["input_tokens"], row.metadata["output_tokens"]) == (3085, 146)
    assert costs.month_total() == Decimal("0.001908")

    # 4. Brief diario (1.T2): mensaje con los 3 leads por score y sus botones.
    sent_before = len(telegram.of("sendMessage"))
    message_id = daily_brief.delay().get()
    brief_payloads = telegram.of("sendMessage")[sent_before:]
    assert len(brief_payloads) == 1
    brief_msg = brief_payloads[0]
    assert brief_msg["chat_id"] == OWNER
    text = brief_msg["text"]
    assert "Brief de leads" in text and "USD 0,00 de 10,00" in text
    assert text.index("La Tuerca") < text.index("El Tornillo") < text.index("Ruta 9")
    keyboard = brief_msg["reply_markup"]["inline_keyboard"]
    assert len(keyboard) == 3
    tuerca = lead_by_name("Ferretería La Tuerca")
    contactar = keyboard[0][0]
    assert contactar["text"].endswith("Contactar")
    assert contactar["callback_data"] == f"lead:{tuerca.id}:contactar"

    # 5. Ulises toca "Contactar": Telegram hace POST al webhook con el callback.
    original = {
        "message_id": message_id,
        "date": 1790000000,
        "text": text,
        "reply_markup": brief_msg["reply_markup"],
    }
    resp = post_webhook(client, owner_callback(contactar["callback_data"], original))
    assert resp.status_code == 200
    tuerca.refresh_from_db()
    assert tuerca.status == LeadStatus.CONTACTAR.value
    assert tuerca.interactions.filter(kind=InteractionKind.ESTADO.value).count() == 1
    answers = telegram.of("answerCallbackQuery")
    assert len(answers) == 1 and answers[0]["callback_query_id"] == "cbq-1"
    edits = telegram.of("editMessageText")
    assert len(edits) == 1 and edits[0]["message_id"] == message_id
    edited_rows = edits[0]["reply_markup"]["inline_keyboard"]
    assert edited_rows[0] == [{"text": "1. ✅ Para contactar", "callback_data": f"lead:{tuerca.id}:ok"}]
    assert len(edited_rows[1]) == 3  # los otros dos siguen con sus 3 botones
    # Los otros leads no cambiaron.
    assert lead_by_name("Ferretería El Tornillo").status == LeadStatus.SUGERIDO.value

    # 6. /pendientes por el webhook: aparece La Tuerca.
    sent_before = len(telegram.of("sendMessage"))
    resp = post_webhook(client, owner_command("/pendientes"))
    assert resp.status_code == 200
    replies = telegram.of("sendMessage")[sent_before:]
    assert len(replies) == 1
    reply = replies[0]["text"]
    assert "Para contactar* (1)" in reply
    assert "Ferretería La Tuerca" in reply and f"#{tuerca.id}" in reply
    assert "03472 15-555555" in reply
    assert "El Tornillo" not in reply

    # Nada de esto generó gasto extra (Telegram no se cobra).
    assert ApiCost.objects.count() == 2


# --- Seguridad ------------------------------------------------------------------


def test_update_de_otro_chat_no_genera_requests(real_ports, telegram, client):
    lead = registry.get_lead_repository().upsert_from_place(
        PlaceData(place_id="ChIJ_otro_chat", nombre="Kiosco Ajeno", rubro=RUBRO_KIOSCO, localidad="Leones, Córdoba")
    )
    registry.get_lead_repository().set_status(lead.id, LeadStatus.SUGERIDO)
    intruso = 999999
    message = {"message_id": 1, "date": 0, "text": "brief"}
    for update in (
        owner_command("/pendientes", chat_id=intruso),
        owner_command("/lead Kiosco", chat_id=intruso),
        owner_callback(f"lead:{lead.id}:contactar", message, chat_id=intruso),
    ):
        assert post_webhook(client, update).status_code == 200
    assert telegram.any.call_count == 0
    assert registry.get_lead_repository().get(lead.id).status == LeadStatus.SUGERIDO


def test_webhook_con_secreto_invalido(real_ports, telegram, client):
    assert post_webhook(client, owner_command("/pendientes"), secret="otro").status_code == 403
    resp = client.post("/tg/otro-path", data="{}", content_type="application/json",
                       headers={"X-Telegram-Bot-Api-Secret-Token": SECRET})
    assert resp.status_code == 404
    assert telegram.any.call_count == 0



# --- Presupuesto ----------------------------------------------------------------


def _seed_nuevo(n: int = 2) -> list[int]:
    repo = registry.get_lead_repository()
    return [
        repo.upsert_from_place(
            PlaceData(place_id=f"ChIJ_budget_{i}", nombre=f"Comercio {i}", rubro=RUBRO_KIOSCO, localidad="Leones, Córdoba")
        ).id
        for i in range(n)
    ]


def test_presupuesto_9_50_sigue_haiku_sin_sonnet(real_ports, anthropic_api):
    costs.track("anthropic:haiku", "gasto sembrado", "9.50")
    ids = _seed_nuevo()
    batch_id = score_pending.delay().get()
    assert batch_id == anthropic_api.batch_id
    assert anthropic_api.create.call_count == 1
    assert {req["params"]["model"] for req in anthropic_api.requests} == {"claude-haiku-4-5"}
    assert ScoreBatch.objects.get().lead_ids == sorted(ids)
    # Con USD 9,50 Sonnet está cortado (techo 9): un pedido de Sonnet cae a Haiku.
    assert not costs.allow("anthropic:sonnet", 0)
    llm = registry.get_llm_client()
    assert isinstance(llm, AnthropicLLMClient)
    assert llm.choose_model("sonnet", lambda alias: Decimal("0.001")) == "haiku"
    assert not ApiCost.objects.filter(metadata__modelo="sonnet").exists()


def test_presupuesto_10_no_llama_a_anthropic(real_ports, anthropic_api):
    costs.track("anthropic:haiku", "gasto sembrado", "10")
    ids = _seed_nuevo()
    assert score_pending.delay().get() is None
    assert anthropic_api.create.call_count == 0
    assert anthropic_api.retrieve.call_count == 0
    assert not ScoreBatch.objects.exists()
    repo = registry.get_lead_repository()
    assert {repo.get(i).status for i in ids} == {LeadStatus.NUEVO}
    assert ApiCost.objects.count() == 1  # solo el sembrado


# --- Contrato web_check (1.D3) ↔ ficha de /lead (1.T3) ---------------------------


@pytest.mark.xfail(
    strict=True,
    reason="bug: apps/bot/handlers/commands_leads.py:87 lee web_check['mobile'] y ['whatsapp'], "
    "pero 1.D3 guarda 'viewport' y 'whatsapp_link': la ficha nunca muestra mobile/WhatsApp",
)
def test_ficha_muestra_mobile_y_whatsapp_del_web_check(real_ports, places_api, telegram, client):
    prospect_weekly.delay().get()
    tornillo = lead_by_name("Ferretería El Tornillo")
    assert tornillo.web_check["viewport"] is False and tornillo.web_check["whatsapp_link"] is False
    sent_before = len(telegram.of("sendMessage"))
    assert post_webhook(client, owner_command("/lead Tornillo")).status_code == 200
    ficha = telegram.of("sendMessage")[sent_before]["text"]
    assert "HTTPS ✗" in ficha  # esta clave sí coincide
    assert "mobile ✗" in ficha and "WhatsApp ✗" in ficha
