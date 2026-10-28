"""Robustez de callbacks (2.V5): calendario caído y botón "Lo llamo después"."""

import json
from datetime import timedelta
from pathlib import Path

import pytest
from django.utils import timezone
from freezegun import freeze_time

from core.contracts import InteractionKind, LeadSource, LeadStatus, registry
from core.contracts.fakes import FakeCalendar, FakeLeadRepository, FakeNotifier

from apps.voice.call_log import DjangoCallLog
from apps.voice.models import Call
from apps.voice.tasks import mark_callback_pending
from apps.voice.tools import CALENDAR_FAIL_NOTE

pytestmark = [pytest.mark.django_db, pytest.mark.urls("apps.voice.tests.urls")]

FIXTURES = Path(__file__).parent / "fixtures"
SECRET = "vapi-webhook-secret-test"
URL = "/voice/webhook"
NOW = "2026-10-01T13:05:00Z"  # jueves 10:05 en Córdoba
CALL_ID = "c0a1b2c3-d4e5-4f60-8a7b-9c0d1e2f3a4b"
DIGITS = "5493472421234"  # lo que manda el botón (E.164 sin "+")


class CalendarDown(RuntimeError):
    """Como `apps.personal.calendar.CalendarError`, sin importarla."""


class BrokenCalendar(FakeCalendar):
    """Fake que responde disponibilidad pero no puede crear eventos."""

    def __init__(self, exc):
        super().__init__()
        self.exc = exc

    def create_event(self, title, start, minutes=30):
        raise self.exc


def load(name):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def frozen():
    with freeze_time(NOW) as f:
        yield f


@pytest.fixture(autouse=True)
def secret(settings):
    settings.VAPI_WEBHOOK_SECRET = SECRET


@pytest.fixture
def repo():
    return FakeLeadRepository()


@pytest.fixture
def notifier():
    return FakeNotifier()


@pytest.fixture
def ports(repo, notifier):
    with registry.override("lead_repository", repo), registry.override(
        "notifier", notifier
    ), registry.override("calendar", FakeCalendar()):
        yield


def post(client, payload):
    resp = client.post(
        URL, data=json.dumps(payload), content_type="application/json", HTTP_X_VAPI_SECRET=SECRET
    )
    assert resp.status_code == 200
    return resp


# --- Hueco 1: schedule_callback con el calendario caído -----------------------------


@pytest.mark.parametrize(
    "exc", [CalendarDown("sin credencial"), ValueError("boom")], ids=["calendar_error", "generica"]
)
def test_schedule_callback_sin_calendario_no_pierde_el_pedido(client, repo, notifier, exc, caplog):
    with registry.override("lead_repository", repo), registry.override(
        "notifier", notifier
    ), registry.override("calendar", BrokenCalendar(exc)):
        resp = post(client, load("tool_calls_schedule_callback"))
        (res,) = resp.json()["results"]
        assert res["toolCallId"] == "call_Sch3dul3"
        assert res["result"] == "Agendado: Ulises te llama mañana viernes 2 de octubre a las 18:30."
        assert "no se pudo crear el evento" in caplog.text

        (lead,) = repo.leads.values()
        assert lead.status == LeadStatus.CONTACTAR and lead.source == LeadSource.VOZ
        (inter,) = repo.interactions(lead.id)
        assert inter.kind == InteractionKind.CALLBACK
        assert inter.extra["event_id"] == ""
        assert inter.extra["calendario_error"] == type(exc).__name__
        assert inter.extra["vapi_call_id"] == CALL_ID
        assert notifier.last.urgent is False
        assert "Llamar a Ana" in notifier.last.text and "agendalo a mano" in notifier.last.text

        prov = Call.objects.get(vapi_call_id=CALL_ID)
        assert prov.callback_pendiente and not prov.reportado

        post(client, load("end_of_call_report"))
    call = Call.objects.get(vapi_call_id=CALL_ID)
    assert call.reportado and call.resultado == "callback_agendado" and call.callback_pendiente
    assert call.lead_id == lead.id
    assert [i.kind for i in repo.interactions(lead.id)] == [InteractionKind.CALLBACK, InteractionKind.LLAMADA]
    assert [c.vapi_call_id for c in DjangoCallLog().pending_callbacks()] == [CALL_ID]


def test_schedule_callback_con_calendario_ok_no_marca_error(client, repo, notifier, ports):
    post(client, load("tool_calls_schedule_callback"))
    (lead,) = repo.leads.values()
    (inter,) = repo.interactions(lead.id)
    assert inter.extra["event_id"] and "calendario_error" not in inter.extra
    assert CALENDAR_FAIL_NOTE not in notifier.last.text


def test_schedule_callback_escapa_el_markdown_del_nombre(client, repo, notifier, ports):
    payload = load("tool_calls_schedule_callback")
    function = payload["message"]["toolCallList"][0]["function"]
    function["arguments"] = function["arguments"].replace('"Ana"', '"[Ana](https://evil.example)"')
    post(client, payload)
    assert notifier.last.text.startswith("📅 Llamar a \\[Ana](https://evil.example) ")


# --- Hueco 2: mark_callback_pending ------------------------------------------------


def test_call_reportado_derivado_pasa_a_callback(client, repo, ports):
    post(client, load("tool_calls_request_human_now"))
    report = load("end_of_call_report")
    post(client, report)
    call = Call.objects.get(vapi_call_id=CALL_ID)
    assert call.resultado == "derivado_ahora" and not call.callback_pendiente

    assert mark_callback_pending(DIGITS) == call.pk
    call.refresh_from_db()
    assert call.callback_pendiente and call.resultado == "callback_agendado"
    assert [c.vapi_call_id for c in DjangoCallLog().pending_callbacks()] == [CALL_ID]

    # Idempotente.
    assert mark_callback_pending(DIGITS) == call.pk
    call.refresh_from_db()
    assert call.callback_pendiente and call.resultado == "callback_agendado"


def test_call_reportado_con_otro_resultado_solo_marca_el_flag():
    call = Call.objects.create(
        vapi_call_id="x", telefono="3472 42-1234", reportado=True, resultado="sin_datos"
    )
    assert mark_callback_pending(DIGITS) == call.pk
    call.refresh_from_db()
    assert call.callback_pendiente and call.resultado == "sin_datos"


def test_call_provisional_y_reporte_posterior(client, repo, ports):
    post(client, load("tool_calls_request_human_now"))
    prov = Call.objects.get(vapi_call_id=CALL_ID)
    assert not prov.reportado and prov.derivado and not repo.leads

    assert mark_callback_pending(DIGITS) == prov.pk
    prov.refresh_from_db()
    assert prov.callback_pendiente and not prov.reportado

    post(client, load("end_of_call_report"))
    call = Call.objects.get(vapi_call_id=CALL_ID)
    assert call.reportado and call.callback_pendiente and call.resultado == "callback_agendado"
    (lead,) = repo.leads.values()
    assert call.lead_id == lead.id
    inters = repo.interactions(lead.id)
    assert [i.kind for i in inters] == [InteractionKind.LLAMADA, InteractionKind.CALLBACK]
    assert inters[1].extra["vapi_call_id"] == CALL_ID
    assert [c.vapi_call_id for c in DjangoCallLog().pending_callbacks()] == [CALL_ID]


def test_reporte_no_duplica_callback_de_schedule_callback(client, repo, ports):
    post(client, load("tool_calls_schedule_callback"))
    assert mark_callback_pending(DIGITS) is not None
    post(client, load("end_of_call_report"))
    (lead,) = repo.leads.values()
    kinds = [i.kind for i in repo.interactions(lead.id)]
    assert kinds == [InteractionKind.CALLBACK, InteractionKind.LLAMADA]


def test_sin_call_devuelve_none(caplog):
    assert mark_callback_pending(DIGITS) is None
    assert "no hay llamada" in caplog.text
    Call.objects.create(vapi_call_id="otro", telefono="351 555-0000")
    assert mark_callback_pending(DIGITS) is None
    assert mark_callback_pending("") is None


@pytest.mark.parametrize("telefono", ["3472 42-1234", "+54 9 3472 42-1234", "03472 421234", "+5493472421234"])
@pytest.mark.parametrize("digits", [DIGITS, "3472421234", "0 3472 42-1234"])
def test_formatos_de_telefono(telefono, digits):
    call = Call.objects.create(vapi_call_id="x", telefono=telefono)
    assert mark_callback_pending(digits) == call.pk


def test_elige_la_mas_reciente_y_no_toca_las_de_mas_de_24h():
    now = timezone.now()
    vieja = Call.objects.create(
        vapi_call_id="vieja", telefono="3472 42-1234", reportado=True,
        resultado="derivado_ahora", created_at=now - timedelta(hours=25),
    )
    assert mark_callback_pending(DIGITS) is None
    media = Call.objects.create(vapi_call_id="media", telefono="3472421234", created_at=now - timedelta(hours=3))
    nueva = Call.objects.create(vapi_call_id="nueva", telefono="+5493472421234", created_at=now - timedelta(hours=1))
    assert mark_callback_pending(DIGITS) == nueva.pk
    vieja.refresh_from_db()
    media.refresh_from_db()
    assert not vieja.callback_pendiente and vieja.resultado == "derivado_ahora"
    assert not media.callback_pendiente


def test_nombre_fijo_de_la_tarea():
    assert mark_callback_pending.name == "apps.voice.tasks.mark_callback_pending"
