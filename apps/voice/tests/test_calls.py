"""Registro de llamadas (2.V3): `end-of-call-report`, `CallLog`, purga de transcripciones."""

import copy
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from freezegun import freeze_time

from core.contracts import InteractionKind, LeadSource, LeadStatus, registry
from core.contracts.conformance import CALL_LOG_CHECKS
from core.contracts.fakes import FakeCalendar, FakeCallLog, FakeLeadRepository, FakeNotifier
from core.costs.models import ApiCost

from apps.voice.call_log import DjangoCallLog
from apps.voice.models import Call
from apps.voice.report import NOTIFY_TASK
from apps.voice.tasks import purge_transcripts

pytestmark = [pytest.mark.django_db, pytest.mark.urls("apps.voice.tests.urls")]

FIXTURES = Path(__file__).parent / "fixtures"
SECRET = "vapi-webhook-secret-test"
URL = "/voice/webhook"
NOW = "2026-10-01T13:05:00Z"
CALL_ID = "c0a1b2c3-d4e5-4f60-8a7b-9c0d1e2f3a4b"
CALL_ID_TOOLS = "d1b2c3d4-e5f6-4a70-8b8c-9d0e1f2a3b4c"


def load(name):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def frozen():
    with freeze_time(NOW):
        yield


@pytest.fixture(autouse=True)
def secret(settings):
    settings.VAPI_WEBHOOK_SECRET = SECRET


@pytest.fixture
def repo():
    repo = FakeLeadRepository()
    with registry.override("lead_repository", repo), registry.override(
        "notifier", FakeNotifier()
    ), registry.override("calendar", FakeCalendar()):
        yield repo


def post(client, payload):
    resp = client.post(
        URL, data=json.dumps(payload), content_type="application/json", HTTP_X_VAPI_SECRET=SECRET
    )
    assert resp.status_code == 200
    return resp


# --- Conformidad -------------------------------------------------------------------


@pytest.mark.parametrize("check", CALL_LOG_CHECKS, ids=lambda c: c.__name__)
@pytest.mark.parametrize("factory", [FakeCallLog, DjangoCallLog], ids=["fake", "django"])
def test_conformidad_call_log(factory, check):
    check(factory())


def test_registry_con_django_call_log(settings):
    settings.JARVIS_PORTS = {"call_log": "apps.voice.call_log.DjangoCallLog"}
    registry.reset()
    try:
        assert isinstance(registry.get_call_log(), DjangoCallLog)
    finally:
        registry.reset()


def test_call_log_no_lista_provisionales():
    Call.objects.create(vapi_call_id="prov", nombre="Ana", callback_pendiente=True)
    log = DjangoCallLog()
    assert log.recent() == [] and log.pending_callbacks() == []


# --- Reporte grabado ----------------------------------------------------------------


def test_reporte_con_tools_crea_call_costo_y_lead(client, repo, send_task):
    post(client, load("end_of_call_report_con_tools"))

    call = Call.objects.get(vapi_call_id=CALL_ID_TOOLS)
    assert call.reportado
    assert call.duracion_seg == 120  # de startedAt/endedAt (no hay durationSeconds)
    assert call.costo_usd == Decimal("0.2107")
    assert call.resultado == "derivado_ahora" and not call.callback_pendiente
    assert call.resumen.startswith("Ana (Panadería La Espiga) pidió hablar ahora")  # analysis.summary
    # el intento fallido (TELEFONO_INVALIDO, "Anita") se ignora
    assert (call.nombre, call.negocio, call.telefono) == ("Ana", "Panadería La Espiga", "3472 42-1234")
    assert call.transcript.startswith("AI: Hola")
    assert call.recording_url == call.transcript_url == "https://storage.vapi.ai/fake-recording-2.wav"
    assert call.created_at == datetime(2026, 10, 1, 13, 0, 5, 500000, tzinfo=timezone.utc)

    cost = ApiCost.objects.get()
    assert (cost.proveedor, cost.concepto, cost.usd) == ("vapi", "llamada", Decimal("0.210700"))
    assert cost.metadata["vapi_call_id"] == CALL_ID_TOOLS
    assert cost.metadata["duracion_seg"] == 120
    assert cost.metadata["breakdown"]["total"] == 0.2107

    lead = repo.get(call.lead_id)
    assert lead.nombre == "Ana" and lead.telefono == "3472 42-1234"
    assert lead.status == LeadStatus.CONTACTAR and lead.source == LeadSource.VOZ
    [inter] = repo.interactions(lead.id)
    assert inter.kind == InteractionKind.LLAMADA
    assert inter.text == call.resumen
    assert inter.extra["vapi_call_id"] == CALL_ID_TOOLS and inter.extra["resultado"] == "derivado_ahora"


def test_tool_call_y_despues_reporte(client, repo):
    """`schedule_callback` guarda el Call provisional; el reporte (sin tools en el
    artifact) lo completa y asocia el lead que creó la tool."""
    post(client, load("tool_calls_schedule_callback"))
    prov = Call.objects.get(vapi_call_id=CALL_ID)
    assert not prov.reportado and prov.callback_pendiente and prov.nombre == "Ana"
    [lead] = repo.leads.values()

    post(client, load("end_of_call_report"))
    call = Call.objects.get(vapi_call_id=CALL_ID)
    assert call.reportado and call.resultado == "callback_agendado" and call.callback_pendiente
    assert call.duracion_seg == 185 and call.costo_usd == Decimal("0.1432")
    assert call.lead_id == lead.id and len(repo.leads) == 1
    kinds = [i.kind for i in repo.interactions(lead.id)]
    assert kinds == [InteractionKind.CALLBACK, InteractionKind.LLAMADA]
    assert [c.vapi_call_id for c in DjangoCallLog().pending_callbacks()] == [CALL_ID]


def test_tool_call_fallida_no_guarda_datos(client, repo):
    payload = load("tool_calls_request_human_now")
    payload["message"]["toolCallList"][0]["function"]["arguments"]["telefono"] = "12"
    post(client, payload)
    assert not Call.objects.exists()


def test_reporte_repetido_no_duplica(client, repo, send_task):
    payload = load("end_of_call_report_con_tools")
    post(client, payload)
    post(client, copy.deepcopy(payload))
    assert Call.objects.count() == 1
    assert ApiCost.objects.count() == 1
    assert len(repo.leads) == 1
    assert len(repo.interactions(Call.objects.get().lead_id)) == 1
    assert send_task.call_count == 1


def test_telefono_existente_se_asocia(client, repo):
    existing = repo.create_manual("Panadería La Espiga", "+54 9 3472 421234", status=LeadStatus.SUGERIDO)
    post(client, load("end_of_call_report_con_tools"))
    call = Call.objects.get()
    assert call.lead_id == existing.id
    assert len(repo.leads) == 1
    assert repo.get(existing.id).status == LeadStatus.SUGERIDO  # no se toca el estado
    assert [i.kind for i in repo.interactions(existing.id)] == [InteractionKind.LLAMADA]


def test_sin_telefono_call_sin_lead(client, repo):
    post(client, load("end_of_call_report"))
    call = Call.objects.get(vapi_call_id=CALL_ID)
    assert call.lead_id is None and call.telefono == ""
    assert call.resultado == "sin_datos"  # hubo conversación (185 s) pero no dejó datos
    assert call.resumen.startswith("Ana, de la Panadería")  # `summary` sin analysis
    assert repo.leads == {}
    assert ApiCost.objects.get().usd == Decimal("0.143200")


def test_llamada_corta_es_abandono(client, repo):
    payload = load("end_of_call_report")
    payload["message"]["durationSeconds"] = 8
    payload["message"]["endedReason"] = "customer-ended-call"
    post(client, payload)
    assert Call.objects.get().resultado == "abandono"


def test_error_de_pipeline_es_abandono(client, repo):
    payload = load("end_of_call_report")
    payload["message"]["endedReason"] = "pipeline-error-openai-llm-failed"
    post(client, payload)
    assert Call.objects.get().resultado == "abandono"


def test_costo_en_call_y_sin_costo(client, repo):
    payload = load("end_of_call_report")
    del payload["message"]["cost"]
    payload["message"]["call"]["cost"] = 0.05
    post(client, payload)
    assert ApiCost.objects.get().usd == Decimal("0.050000")

    payload = load("end_of_call_report_con_tools")
    del payload["message"]["cost"]
    post(client, payload)
    assert ApiCost.objects.count() == 1  # sin costo informado no se registra nada
    assert Call.objects.get(vapi_call_id=CALL_ID_TOOLS).costo_usd == 0


def test_reporte_sin_call_id_se_ignora(client, repo, send_task):
    payload = load("end_of_call_report")
    del payload["message"]["call"]
    post(client, payload)
    assert not Call.objects.exists() and not ApiCost.objects.exists()
    send_task.assert_not_called()


def test_send_task_con_el_dict_acordado(client, repo, send_task):
    post(client, load("end_of_call_report_con_tools"))
    call = Call.objects.get()
    send_task.assert_called_once()
    name = send_task.call_args.args[0]
    [data] = send_task.call_args.kwargs["args"]
    assert name == NOTIFY_TASK == "apps.bot.tasks.notify_call_summary"
    assert data == {
        "id": call.pk,
        "vapi_call_id": CALL_ID_TOOLS,
        "duracion_seg": 120,
        "costo_usd": "0.2107",
        "resultado": "derivado_ahora",
        "resumen": call.resumen,
        "lead_id": call.lead_id,
        "transcript_url": "https://storage.vapi.ai/fake-recording-2.wav",
        "nombre": "Ana",
        "telefono": "3472 42-1234",
        "callback_pendiente": False,
        "created_at": "2026-10-01T13:00:05.500000+00:00",
    }
    json.dumps(data)  # serializable para Celery


def test_send_task_que_falla_no_rompe_el_webhook(client, repo, send_task):
    send_task.side_effect = RuntimeError("broker caído")
    post(client, load("end_of_call_report"))
    assert Call.objects.get().reportado


def test_repo_que_falla_guarda_la_llamada_igual(client, repo, monkeypatch):
    def boom(*a, **kw):
        raise RuntimeError("db de leads caída")

    monkeypatch.setattr(repo, "find_by_phone", boom)
    post(client, load("end_of_call_report_con_tools"))
    call = Call.objects.get()
    assert call.reportado and call.lead_id is None
    assert ApiCost.objects.count() == 1


# --- Purga de transcripciones -------------------------------------------------------


def test_purge_transcripts_a_los_30_dias(client, repo):
    post(client, load("end_of_call_report_con_tools"))  # created_at = 2026-10-01 13:00:05
    reciente = Call.objects.create(
        vapi_call_id="nueva", transcript="hola", transcript_url="https://x.invalid/t",
        created_at=datetime(2026, 10, 20, tzinfo=timezone.utc), reportado=True,
    )

    with freeze_time("2026-10-31T12:00:00Z"):  # 29 días y pico
        assert purge_transcripts() == 0

    with freeze_time("2026-10-31T13:00:06Z"):  # 30 días y 1 s
        assert purge_transcripts.delay().get() == 1

    vieja = Call.objects.get(vapi_call_id=CALL_ID_TOOLS)
    assert (vieja.transcript, vieja.transcript_url, vieja.recording_url) == ("", "", "")
    assert vieja.resumen and vieja.costo_usd == Decimal("0.2107") and vieja.lead_id  # se conserva
    reciente.refresh_from_db()
    assert reciente.transcript == "hola"
    assert purge_transcripts.name == "apps.voice.tasks.purge_transcripts"


# --- Admin --------------------------------------------------------------------------


@pytest.mark.urls("core.urls")
def test_admin_solo_lectura(admin_client):
    call = Call.objects.create(vapi_call_id="v-admin", nombre="Ana", resultado="sin_datos", reportado=True)
    assert admin_client.get("/admin/voice/call/?resultado=sin_datos").status_code == 200
    assert admin_client.get(f"/admin/voice/call/{call.pk}/change/").status_code == 200
    assert admin_client.get("/admin/voice/call/add/").status_code == 403
    admin_client.post(f"/admin/voice/call/{call.pk}/change/", {"nombre": "Otro"})
    call.refresh_from_db()
    assert call.nombre == "Ana"
