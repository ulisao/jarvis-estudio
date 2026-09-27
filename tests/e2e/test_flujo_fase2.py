"""2.Q — Integración Fase 2: llamada → `request_human_now` → aviso en Telegram →
"Lo llamo después" → `end-of-call-report` → `Call` + `Lead` + `ApiCost` → resumen →
/llamadas. Más degradación por presupuesto y seguridad del webhook de Vapi.

Implementaciones reales en el registry (`DjangoLeadRepository`, `TelegramNotifier`,
`DjangoCallLog`); calendario fake (4.P2 va en paralelo). HTTP de Telegram con respx
(`assert_all_mocked`). `send_task` de 2.V3 no corre en eager: `SendTaskSpy` lo
intercepta y ejecuta la tarea real con los mismos args (ver `conftest.py`).
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from unittest import mock

import pytest
from freezegun import freeze_time

from apps.bot import tasks as bot_tasks
from apps.leads.models import Interaction as InteractionModel
from apps.leads.models import Lead as LeadModel
from apps.voice.models import Call as CallModel
from apps.voice.models import VapiAssistant
from apps.voice.tools import NO_SERVICE
from conftest import (
    OWNER,
    PUBLIC_BASE,
    owner_callback,
    owner_command,
    post_vapi,
    post_webhook,
    voice_fixture,
)
from core import costs
from core.contracts import registry
from core.contracts.types import InteractionKind, LeadSource, LeadStatus
from core.costs.models import ApiCost

pytestmark = pytest.mark.django_db

# 01/10/2026 10:05 en Córdoba: mismo mes que el `startedAt` de las fixtures de Vapi.
NOW = "2026-10-01T13:05:00Z"
CALL_ID = "c0a1b2c3-d4e5-4f60-8a7b-9c0d1e2f3a4b"  # tool_calls_request_human_now + end_of_call_report
DIGITS = "5493472421234"  # "3472 42-1234" en E.164 sin "+"
WHO = "Ana (Panadería La Espiga)"


@pytest.fixture(autouse=True)
def frozen():
    with freeze_time(NOW):
        yield


def human_now_payload() -> dict:
    return voice_fixture("tool_calls_request_human_now.json")


def report_payload() -> dict:
    """`end_of_call_report.json` (misma call que la tool-call) con un resumen coherente
    con un pedido de hablar ahora."""
    payload = voice_fixture("end_of_call_report.json")
    payload["message"]["summary"] = "Ana, de la Panadería La Espiga, quiere hablar ya con Ulises por una web."
    return payload


def sent_texts(telegram) -> list[str]:
    return [p["text"] for p in telegram.of("sendMessage")]


# --- Flujo completo -------------------------------------------------------------


def test_flujo_completo_fase2(voice_ports, telegram, send_task, client):
    for port in ("lead_repository", "notifier", "call_log"):
        assert not registry.is_fake(port)
    assert registry.is_fake("calendar")
    assert type(registry.get_call_log()).__name__ == "DjangoCallLog"

    # 1. Durante la llamada el asistente usa request_human_now.
    resp = post_vapi(client, human_now_payload())
    assert resp.status_code == 200
    assert resp.json() == {
        "results": [
            {"toolCallId": "call_Hum4nN0w", "result": "Listo, le avisé a Ulises; si puede te llama en unos minutos."}
        ]
    }

    # 2. Aviso urgente en Telegram (suena), con Llamar / WhatsApp / Lo llamo después.
    (urgent,) = telegram.of("sendMessage")
    assert urgent["chat_id"] == OWNER
    assert urgent["text"] == f"🔴 Quiere hablar ahora: {WHO}\n📞 3472 42-1234"
    assert urgent["disable_notification"] is False
    rows = urgent["reply_markup"]["inline_keyboard"]
    assert rows == [
        [
            {"text": "📞 Llamar", "url": f"{PUBLIC_BASE}/tg/llamar/+{DIGITS}"},
            {"text": "💬 WhatsApp", "url": f"https://wa.me/{DIGITS}"},
        ],
        [{"text": "⏰ Lo llamo después", "callback_data": f"llamar_despues:{DIGITS}"}],
    ]
    # Call provisional con los datos del cliente; todavía sin reporte ni costo.
    provisional = CallModel.objects.get(vapi_call_id=CALL_ID)
    assert (provisional.nombre, provisional.negocio, provisional.telefono) == ("Ana", "Panadería La Espiga", "3472 42-1234")
    assert provisional.derivado is True and provisional.reportado is False
    assert not ApiCost.objects.exists() and not LeadModel.objects.exists()
    assert registry.get_call_log().recent() == []  # las provisionales no se listan

    # 3. Ulises toca "Lo llamo después": recordatorio a 2 horas.
    original = {
        "message_id": 500,
        "date": 1790859700,
        "text": urgent["text"],
        "reply_markup": urgent["reply_markup"],
    }
    with mock.patch.object(bot_tasks.remind_callback, "apply_async") as apply_async:
        assert post_webhook(client, owner_callback(f"llamar_despues:{DIGITS}", original)).status_code == 200
    apply_async.assert_called_once_with(args=[DIGITS], kwargs={"who": WHO}, countdown=7200)
    (answer,) = telegram.of("answerCallbackQuery")
    assert answer["text"] == "Te lo recuerdo en 2 horas"
    (edit,) = telegram.of("editMessageText")
    assert edit["message_id"] == 500
    assert "te lo recuerdo a las 12:05" in edit["text"]  # 10:05 Córdoba + 2 h
    assert [[b["text"] for b in row] for row in edit["reply_markup"]["inline_keyboard"]] == [["📞 Llamar", "💬 WhatsApp"]]
    # El recordatorio (ejecutado a mano, como lo haría el worker a las 2 horas).
    bot_tasks.remind_callback.apply(args=[DIGITS], kwargs={"who": WHO}).get()
    reminder = telegram.of("sendMessage")[-1]
    assert reminder["text"] == f"⏰ Recordatorio: llamar a +{DIGITS} ({WHO})"
    assert reminder["reply_markup"]["inline_keyboard"][0][0]["url"] == f"{PUBLIC_BASE}/tg/llamar/+{DIGITS}"

    # 4. Fin de la llamada: end-of-call-report.
    sent_before = len(telegram.of("sendMessage"))
    resp = post_vapi(client, report_payload())
    assert resp.status_code == 200 and resp.json() == {}

    call = CallModel.objects.get(vapi_call_id=CALL_ID)
    assert CallModel.objects.count() == 1
    assert call.reportado is True
    assert call.duracion_seg == 185 and call.costo_usd == Decimal("0.1432")
    assert call.resultado == CallModel.Resultado.DERIVADO_AHORA
    assert call.callback_pendiente is False
    assert call.created_at == datetime(2026, 10, 1, 13, 0, 5, 500000, tzinfo=timezone.utc)
    assert call.recording_url == "https://storage.vapi.ai/fake-recording.wav"

    # ApiCost vapi con el costo del reporte.
    (cost_row,) = ApiCost.objects.all()
    assert cost_row.proveedor == "vapi" and cost_row.usd == Decimal("0.143200")
    assert cost_row.metadata["vapi_call_id"] == CALL_ID and cost_row.metadata["duracion_seg"] == 185
    assert cost_row.metadata["breakdown"]["total"] == 0.1432
    assert costs.month_by_provider()["vapi"] == Decimal("0.143200")

    # Lead nuevo en `contactar`, source voz, con la Interaction de la llamada.
    (lead_row,) = LeadModel.objects.all()
    assert call.lead_id == lead_row.id
    lead = registry.get_lead_repository().get(lead_row.id)
    assert lead.status == LeadStatus.CONTACTAR and lead.source == LeadSource.VOZ
    assert lead.nombre == "Ana" and lead.telefono == "3472 42-1234"
    assert registry.get_lead_repository().find_by_phone(f"+{DIGITS}").id == lead.id
    (llamada,) = InteractionModel.objects.filter(lead_id=lead.id)
    assert llamada.kind == InteractionKind.LLAMADA.value
    assert llamada.text == report_payload()["message"]["summary"]
    assert llamada.extra["vapi_call_id"] == CALL_ID
    assert llamada.extra["resultado"] == "derivado_ahora" and llamada.extra["duracion_seg"] == 185

    # 5. Resumen en Telegram (la tarea real, disparada por send_task).
    assert [name for name, _, _ in send_task.sent] == ["apps.bot.tasks.notify_call_summary"]
    (_, args, _) = send_task.sent[0]
    assert args[0]["vapi_call_id"] == CALL_ID and args[0]["lead_id"] == lead.id
    (summary,) = telegram.of("sendMessage")[sent_before:]
    assert send_task.results == [502]  # message_id del resumen (500 aviso, 501 recordatorio)
    text = summary["text"]
    assert summary["disable_notification"] is True
    assert text.startswith("📞 *Llamada terminada* — Ana")
    assert "3 min 05 s" in text and "USD 0.14" in text and "derivado\\_ahora" in text
    assert "quiere hablar ya con Ulises" in text
    assert f"{PUBLIC_BASE}/admin/leads/lead/{lead.id}/change/" in text
    assert "Transcripción: https://storage.vapi.ai/fake-recording.wav" in text

    # 6. Reporte repetido (Vapi reintenta): no duplica ApiCost, Call ni el aviso.
    msgs_before = len(telegram.calls)
    assert post_vapi(client, report_payload()).status_code == 200
    assert ApiCost.objects.count() == 1 and CallModel.objects.count() == 1
    assert LeadModel.objects.count() == 1 and InteractionModel.objects.count() == 1
    assert len(send_task.sent) == 1 and len(telegram.calls) == msgs_before

    # 7. /llamadas por el webhook: la llamada y el gasto de voz del mes.
    assert post_webhook(client, owner_command("/llamadas")).status_code == 200
    reply = telegram.of("sendMessage")[-1]
    body = reply["text"]
    assert "📞 *Últimas llamadas*" in body
    assert "• 01/10 10:00 · Ana · 3:05 · USD 0,14 · 🔴 Derivada en vivo" in body
    assert "🎙 *Voz este mes:* USD 0,14 · 4 min" in body
    assert "Para devolver" not in body and "cortada" not in body
    assert reply["reply_markup"]["inline_keyboard"][0][0]["callback_data"].endswith(str(lead.id))

    # Telegram no se cobra: el único gasto es la llamada.
    assert ApiCost.objects.count() == 1


def test_reporte_sin_tool_call_previa_queda_sin_lead(voice_ports, telegram, send_task, client):
    """Reporte sin datos del cliente (ni tool-call previa ni tools en el artifact)."""
    assert post_vapi(client, report_payload()).status_code == 200
    assert len(send_task.sent) == 1
    # Sin tool-call previa, los datos no vienen en artifact.messages: sin lead.
    call = CallModel.objects.get(vapi_call_id=CALL_ID)
    assert call.reportado and call.lead_id is None
    assert "Sin lead asociado" in telegram.of("sendMessage")[-1]["text"]
    before = ApiCost.objects.count()
    post_vapi(client, report_payload())
    assert ApiCost.objects.count() == before and len(send_task.sent) == 1


def test_reporte_con_tools_en_artifact_crea_lead_sin_tool_call_previa(voice_ports, telegram, send_task, client):
    """Si el `tool-calls` no llegó a guardarse, los datos salen del artifact del reporte
    (y el intento fallido con teléfono inválido se ignora)."""
    payload = voice_fixture("end_of_call_report_con_tools.json")
    assert post_vapi(client, payload).status_code == 200
    call = CallModel.objects.get(vapi_call_id=payload["message"]["call"]["id"])
    assert (call.nombre, call.telefono) == ("Ana", "3472 42-1234")
    assert call.resultado == CallModel.Resultado.DERIVADO_AHORA
    assert call.duracion_seg == 120 and call.costo_usd == Decimal("0.2107")
    lead = registry.get_lead_repository().get(call.lead_id)
    assert lead.source == LeadSource.VOZ and lead.status == LeadStatus.CONTACTAR
    assert ApiCost.objects.get().usd == Decimal("0.210700")


def test_llamada_de_lead_existente_no_duplica_lead(voice_ports, telegram, send_task, client):
    repo = registry.get_lead_repository()
    existing = repo.create_manual("Panadería La Espiga", "03472 421234", status=LeadStatus.SUGERIDO)
    post_vapi(client, human_now_payload())
    post_vapi(client, report_payload())
    assert LeadModel.objects.count() == 1
    call = CallModel.objects.get(vapi_call_id=CALL_ID)
    assert call.lead_id == existing.id
    assert repo.get(existing.id).status == LeadStatus.SUGERIDO  # no se pisa el estado
    assert InteractionModel.objects.filter(lead_id=existing.id, kind=InteractionKind.LLAMADA.value).count() == 1
    # El resumen muestra el nombre del lead.
    assert "Ana (Panadería La Espiga)" in telegram.of("sendMessage")[-1]["text"]


def test_lo_llamo_despues_despues_del_reporte_queda_en_el_lead(voice_ports, telegram, send_task, client):
    """Si Ulises toca "Lo llamo después" con el lead ya creado por el reporte, el
    teléfono E.164 del botón encuentra al lead ("3472 42-1234") y queda la Interaction."""
    post_vapi(client, human_now_payload())
    urgent = telegram.of("sendMessage")[0]
    post_vapi(client, report_payload())
    lead_id = CallModel.objects.get(vapi_call_id=CALL_ID).lead_id
    original = {"message_id": 500, "date": 1790859700, "text": urgent["text"], "reply_markup": urgent["reply_markup"]}
    with mock.patch.object(bot_tasks.remind_callback, "apply_async") as apply_async:
        post_webhook(client, owner_callback(f"llamar_despues:{DIGITS}", original))
    assert apply_async.call_args.kwargs["countdown"] == 7200
    kinds = list(InteractionModel.objects.filter(lead_id=lead_id).values_list("kind", flat=True).order_by("id"))
    assert kinds == [InteractionKind.LLAMADA.value, InteractionKind.CALLBACK.value]
    callback = InteractionModel.objects.filter(lead_id=lead_id, kind=InteractionKind.CALLBACK.value).get()
    assert callback.extra["telefono"] == f"+{DIGITS}"
    assert callback.extra["remind_at"] == "2026-10-01T15:05:00+00:00"


# --- Degradación por presupuesto --------------------------------------------------


@pytest.fixture
def assistant():
    return VapiAssistant.objects.create(
        name="Jarvis Estudio", vapi_id="asst-sync-1", config_hash="x", synced_at=datetime.now(timezone.utc)
    )


def test_status_habilitado_con_8_usd(voice_ports, assistant, client):
    costs.track("vapi", "gasto sembrado", "8.00")
    data = client.get("/voice/status").json()
    assert data == {
        "enabled": True,
        "reason": "ok",
        "whatsapp_url": "https://wa.me/5493472000000",
        "public_key": "pk-e2e-publica",
        "assistant_id": "asst-sync-1",
    }


def test_degradacion_con_9_usd(voice_ports, assistant, telegram, send_task, client):
    costs.track("vapi", "gasto sembrado", "9.00")

    # /voice/status corta el botón (el widget muestra WhatsApp).
    data = client.get("/voice/status").json()
    assert data["enabled"] is False and data["reason"] == "presupuesto"
    assert data["public_key"] == "" and data["assistant_id"] == ""
    assert data["whatsapp_url"] == "https://wa.me/5493472000000"

    # tool-calls: SIN_SERVICIO sin mandar nada a Telegram ni guardar datos.
    for fixture in ("tool_calls_request_human_now.json", "tool_calls_schedule_callback.json"):
        payload = voice_fixture(fixture)
        resp = post_vapi(client, payload)
        assert resp.status_code == 200
        results = resp.json()["results"]
        ids = [c["id"] for c in payload["message"]["toolCallList"]]
        assert [r["toolCallId"] for r in results] == ids
        assert all(r["result"] == NO_SERVICE and r["result"].startswith("SIN_SERVICIO") for r in results)
    assert telegram.any.call_count == 0
    assert not CallModel.objects.exists() and not LeadModel.objects.exists()

    # assistant-request (solo con número telefónico) también se rechaza.
    resp = post_vapi(client, voice_fixture("assistant_request.json"))
    assert "error" in resp.json() and "assistantId" not in resp.json()

    # Si igual hubo una llamada, su costo real se registra (la plata ya se gastó).
    assert post_vapi(client, report_payload()).status_code == 200
    assert ApiCost.objects.filter(proveedor="vapi").count() == 2
    assert costs.month_by_provider()["vapi"] == Decimal("9.143200")

    # /llamadas avisa que la voz está cortada.
    post_webhook(client, owner_command("/llamadas"))
    assert "⛔ Voz cortada por presupuesto" in telegram.of("sendMessage")[-1]["text"]


def test_degradacion_por_gasto_de_otros_proveedores(voice_ports, assistant, telegram, client):
    """El techo de voz es sobre el gasto total del mes (no solo Vapi)."""
    costs.track("anthropic:haiku", "gasto sembrado", "8.50")  # 8,50 + 0,60 estimado >= 9
    assert client.get("/voice/status").json()["reason"] == "presupuesto"
    result = post_vapi(client, human_now_payload()).json()["results"][0]["result"]
    assert result == NO_SERVICE
    assert telegram.any.call_count == 0


# --- Seguridad --------------------------------------------------------------------


@pytest.mark.parametrize("secret", [None, "", "otro-secreto", "e2e_vapi_secret_012345678"])
def test_webhook_sin_secreto_o_incorrecto_403(voice_ports, telegram, send_task, client, secret):
    for payload in (human_now_payload(), report_payload()):
        assert post_vapi(client, payload, secret=secret).status_code == 403
    assert telegram.any.call_count == 0
    assert not CallModel.objects.exists() and not LeadModel.objects.exists()
    assert not ApiCost.objects.exists() and send_task.sent == []


def test_webhook_sin_secreto_configurado_rechaza_todo(voice_ports, telegram, send_task, client):
    voice_ports.VAPI_WEBHOOK_SECRET = ""
    for secret in (None, ""):
        assert post_vapi(client, human_now_payload(), secret=secret).status_code == 403
    assert telegram.any.call_count == 0 and not CallModel.objects.exists()


def test_webhook_solo_post(voice_ports, client):
    assert client.get("/voice/webhook").status_code == 405


def test_payload_sin_tipo_o_json_invalido(voice_ports, telegram, client):
    assert post_vapi(client, {"message": {}}).status_code == 400
    resp = client.post(
        "/voice/webhook", data="no-json", content_type="application/json", headers={"X-Vapi-Secret": "e2e_vapi_secret_0123456789"}
    )
    assert resp.status_code == 400
    assert telegram.any.call_count == 0

