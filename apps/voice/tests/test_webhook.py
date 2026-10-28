"""Webhook de Vapi (2.V2) con payloads grabados (reconstruidos del formato de Vapi)."""

import copy
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from freezegun import freeze_time

from core import costs
from core.contracts import InteractionKind, LeadSource, LeadStatus, registry
from core.contracts.fakes import FakeCalendar, FakeLeadRepository, FakeNotifier

from apps.voice import webhook as vapi_webhook
from apps.voice.models import VapiAssistant
from apps.voice.tools import NO_SERVICE, phone_e164

pytestmark = [pytest.mark.django_db, pytest.mark.urls("apps.voice.tests.urls")]

FIXTURES = Path(__file__).parent / "fixtures"
SECRET = "vapi-webhook-secret-test"
URL = "/voice/webhook"
TZ = ZoneInfo("America/Argentina/Cordoba")
# Jueves 1/10/2026 10:00 en Córdoba.
NOW = "2026-10-01T13:00:00Z"


def load(name):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def frozen():
    with freeze_time(NOW):
        yield


@pytest.fixture
def secret(settings):
    settings.VAPI_WEBHOOK_SECRET = SECRET
    return SECRET


@pytest.fixture
def ports():
    cal, notifier, repo = FakeCalendar(), FakeNotifier(), FakeLeadRepository()
    with registry.override("calendar", cal), registry.override("notifier", notifier), registry.override(
        "lead_repository", repo
    ):
        yield cal, notifier, repo


def post(client, payload, secret=SECRET, raw=None):
    headers = {"HTTP_X_VAPI_SECRET": secret} if secret is not None else {}
    body = raw if raw is not None else json.dumps(payload)
    return client.post(URL, data=body, content_type="application/json", **headers)


def only_result(resp, tool_call_id):
    assert resp.status_code == 200
    results = resp.json()["results"]
    assert len(results) == 1 and results[0]["toolCallId"] == tool_call_id
    return results[0]["result"]


def cut_budget():
    costs.track("vapi", "llamadas del mes", "9")


# --- Seguridad y payloads --------------------------------------------------------------


def test_sin_secreto_configurado_siempre_403(client, settings, ports):
    settings.VAPI_WEBHOOK_SECRET = ""
    assert post(client, load("tool_calls_check_availability"), secret="").status_code == 403
    assert post(client, load("tool_calls_check_availability"), secret="algo").status_code == 403


def test_secreto_ausente_403(client, secret, ports):
    assert post(client, load("tool_calls_check_availability"), secret=None).status_code == 403


def test_secreto_incorrecto_403(client, secret, ports):
    _, notifier, _ = ports
    resp = post(client, load("tool_calls_request_human_now"), secret="otro")
    assert resp.status_code == 403
    assert notifier.sent == []


def test_solo_post(client, secret):
    assert client.get(URL, HTTP_X_VAPI_SECRET=SECRET).status_code == 405


@pytest.mark.parametrize("raw", ["no es json", "[1, 2]", "{}", '{"message": "x"}', '{"message": {}}'])
def test_payload_invalido_400(client, secret, raw):
    assert post(client, None, raw=raw).status_code == 400


def test_tipo_desconocido_200_vacio(client, secret):
    resp = post(client, {"message": {"type": "speech-update", "status": "started"}})
    assert resp.status_code == 200 and resp.json() == {}


# --- check_availability -----------------------------------------------------------------


def test_check_availability(client, secret, ports):
    result = only_result(post(client, load("tool_calls_check_availability")), "call_Av4iL4b1l1ty")
    assert "hoy jueves 1 de octubre entre las 18 y las 21" in result
    assert "mañana viernes 2 de octubre entre las 18 y las 21" in result
    assert "el lunes 5 de octubre entre las 18 y las 21" in result
    assert "2026-10-01T18:00:00-03:00" in result  # ejemplo ISO para schedule_callback


def test_check_availability_saltea_eventos_y_lo_que_ya_paso(client, secret, ports):
    cal, _, _ = ports
    cal.create_event("Ocupado", datetime(2026, 10, 2, 18, 0, tzinfo=TZ), 60)
    with freeze_time("2026-10-01T22:10:00Z"):  # jueves 19:10
        result = only_result(post(client, load("tool_calls_check_availability")), "call_Av4iL4b1l1ty")
    assert "hoy jueves 1 de octubre entre las 19:30 y las 21" in result
    assert "mañana viernes 2 de octubre entre las 19 y las 21" in result


def test_check_availability_sin_horarios(client, secret):
    with registry.override("calendar", FakeCalendar(weekdays=())):
        result = only_result(post(client, load("tool_calls_check_availability")), "call_Av4iL4b1l1ty")
    assert result.startswith("SIN_HORARIOS")


# --- request_human_now -----------------------------------------------------------------


def test_request_human_now_avisa_urgente(client, secret, ports):
    _, notifier, repo = ports
    result = only_result(post(client, load("tool_calls_request_human_now")), "call_Hum4nN0w")
    assert "le avisé a Ulises" in result
    msg = notifier.last
    assert msg.urgent is True
    assert msg.text == "🔴 Quiere hablar ahora: Ana (Panadería La Espiga)\n📞 +5493472421234"
    assert msg.call_link == "tel:+5493472421234"
    assert repo.leads == {}  # el lead lo crea 2.V3 con el reporte


def test_request_human_now_escapa_el_markdown_de_lo_que_dijo_el_cliente(client, secret, ports):
    # El nombre lo dicta quien llama: no puede meter links ni formato en el aviso a Ulises.
    _, notifier, _ = ports
    payload = load("tool_calls_request_human_now")
    args = payload["message"]["toolCallList"][0]["function"]["arguments"]
    args.update(nombre="*Ana*", negocio="[click](https://evil.example)")
    only_result(post(client, payload), "call_Hum4nN0w")
    assert notifier.last.text.startswith("🔴 Quiere hablar ahora: \\*Ana\\* (\\[click](https://evil.example))")


def test_request_human_now_faltan_datos(client, secret, ports):
    _, notifier, _ = ports
    payload = load("tool_calls_request_human_now")
    payload["message"]["toolCallList"][0]["function"]["arguments"] = {"nombre": "Ana", "telefono": ""}
    result = only_result(post(client, payload), "call_Hum4nN0w")
    assert result.startswith("FALTAN_DATOS") and "negocio" in result and "telefono" in result
    assert notifier.sent == []


def test_request_human_now_telefono_incompleto(client, secret, ports):
    _, notifier, _ = ports
    payload = load("tool_calls_request_human_now")
    payload["message"]["toolCallList"][0]["function"]["arguments"]["telefono"] = "42-12"
    assert only_result(post(client, payload), "call_Hum4nN0w").startswith("TELEFONO_INVALIDO")
    assert notifier.sent == []


def test_notifier_roto_devuelve_error_amable(client, secret, ports):
    class Roto(FakeNotifier):
        def send_urgent(self, text, call_link=None):
            raise RuntimeError("telegram caído")

    with registry.override("notifier", Roto()):
        result = only_result(post(client, load("tool_calls_request_human_now")), "call_Hum4nN0w")
    assert result.startswith("ERROR") and "Ulises se va a comunicar" in result


@pytest.mark.parametrize(
    "tel,esperado",
    [("3472 42-1234", "+5493472421234"), ("+54 9 3472 42-1234", "+5493472421234"), ("1 555 1234", "+15551234")],
)
def test_phone_e164(tel, esperado):
    assert phone_e164(tel) == esperado


# --- schedule_callback ----------------------------------------------------------------


def test_schedule_callback_con_argumentos_string(client, secret, ports):
    cal, notifier, repo = ports
    payload = load("tool_calls_schedule_callback")
    assert isinstance(payload["message"]["toolCallList"][0]["function"]["arguments"], str)
    result = only_result(post(client, payload), "call_Sch3dul3")
    assert result == "Agendado: Ulises te llama mañana viernes 2 de octubre a las 18:30."

    (event_id, title, start, minutes), = cal.events
    assert title == "Llamar a Ana" and minutes == 15
    assert start == datetime(2026, 10, 2, 18, 30, tzinfo=TZ)

    (lead,) = repo.leads.values()
    assert lead.nombre == "Ana" and lead.status == LeadStatus.CONTACTAR and lead.source == LeadSource.VOZ
    (inter,) = repo.interactions(lead.id)
    assert inter.kind == InteractionKind.CALLBACK
    assert inter.extra["cuando"] == "2026-10-02T18:30:00-03:00"
    assert inter.extra["event_id"] == event_id
    assert inter.extra["vapi_call_id"] == "c0a1b2c3-d4e5-4f60-8a7b-9c0d1e2f3a4b"
    assert notifier.last.urgent is False and "Llamar a Ana" in notifier.last.text


def test_schedule_callback_reusa_lead_por_telefono(client, secret, ports):
    _, _, repo = ports
    existente = repo.create_manual("Panadería La Espiga", "03472 421234")
    only_result(post(client, load("tool_calls_schedule_callback")), "call_Sch3dul3")
    assert list(repo.leads) == [existente.id]
    assert repo.interactions(existente.id)[0].kind == InteractionKind.CALLBACK


def _with_cuando(cuando):
    payload = load("tool_calls_schedule_callback")
    fn = payload["message"]["toolCallList"][0]["function"]
    args = json.loads(fn["arguments"])
    args["cuando"] = cuando
    fn["arguments"] = json.dumps(args)
    return payload


def test_schedule_callback_no_disponible_ofrece_alternativas(client, secret, ports):
    cal, _, repo = ports
    result = only_result(post(client, _with_cuando("2026-10-03T11:00:00-03:00")), "call_Sch3dul3")  # sábado
    assert result.startswith("NO_DISPONIBLE")
    assert "hoy jueves 1 de octubre entre las 18 y las 21" in result
    assert cal.events == [] and repo.leads == {}


def test_schedule_callback_horario_ocupado(client, secret, ports):
    cal, _, _ = ports
    cal.create_event("Otro", datetime(2026, 10, 2, 18, 30, tzinfo=TZ), 30)
    result = only_result(post(client, load("tool_calls_schedule_callback")), "call_Sch3dul3")
    assert result.startswith("NO_DISPONIBLE")
    assert len(cal.events) == 1


def test_schedule_callback_fecha_invalida(client, secret, ports):
    result = only_result(post(client, _with_cuando("el viernes a la tarde")), "call_Sch3dul3")
    assert result.startswith("FECHA_INVALIDA")


def test_schedule_callback_sin_zona_asume_cordoba(client, secret, ports):
    cal, _, _ = ports
    only_result(post(client, _with_cuando("2026-10-02T19:00:00")), "call_Sch3dul3")
    assert cal.events[0][2] == datetime(2026, 10, 2, 19, 0, tzinfo=TZ)


# --- Formatos de tool-calls -------------------------------------------------------------


def test_argumentos_json_invalidos(client, secret, ports):
    payload = load("tool_calls_schedule_callback")
    payload["message"]["toolCallList"][0]["function"]["arguments"] = "{no json"
    assert only_result(post(client, payload), "call_Sch3dul3").startswith("ERROR: argumentos")


def test_tool_desconocida(client, secret, ports):
    payload = load("tool_calls_check_availability")
    payload["message"]["toolCallList"][0]["function"]["name"] = "borrar_todo"
    assert "no existe" in only_result(post(client, payload), "call_Av4iL4b1l1ty")


def test_solo_tool_with_tool_call_list(client, secret, ports):
    payload = load("tool_calls_check_availability")
    del payload["message"]["toolCallList"]
    assert "entre las 18 y las 21" in only_result(post(client, payload), "call_Av4iL4b1l1ty")


def test_varias_tools_en_un_mensaje(client, secret, ports):
    a = load("tool_calls_check_availability")
    b = load("tool_calls_request_human_now")
    a["message"]["toolCallList"] += b["message"]["toolCallList"]
    resp = post(client, a)
    ids = [r["toolCallId"] for r in resp.json()["results"]]
    assert ids == ["call_Av4iL4b1l1ty", "call_Hum4nN0w"]


# --- Presupuesto -------------------------------------------------------------------------


def test_tools_con_presupuesto_cortado_no_ejecutan(client, secret, ports):
    cal, notifier, repo = ports
    cut_budget()
    assert only_result(post(client, load("tool_calls_request_human_now")), "call_Hum4nN0w") == NO_SERVICE
    assert only_result(post(client, load("tool_calls_schedule_callback")), "call_Sch3dul3") == NO_SERVICE
    assert notifier.sent == [] and cal.events == [] and repo.leads == {}


def test_status_update_con_presupuesto_cortado_se_registra(client, secret, caplog):
    cut_budget()
    resp = post(client, load("status_update_in_progress"))
    assert resp.status_code == 200 and resp.json() == {}
    assert "presupuesto de voz cortado" in caplog.text


def test_assistant_request(client, secret):
    VapiAssistant.objects.create(name="Jarvis Estudio", vapi_id="asst-123", config_hash="x", synced_at=datetime.now(TZ))
    assert post(client, load("assistant_request")).json() == {"assistantId": "asst-123"}
    cut_budget()
    body = post(client, load("assistant_request")).json()
    assert body == {"error": vapi_webhook.REJECT_MESSAGE}


# --- end-of-call-report (2.V3) ----------------------------------------------------------


def test_end_of_call_report_200_vacio(client, secret):
    resp = post(client, load("end_of_call_report"))
    assert resp.status_code == 200 and resp.json() == {}


def test_punto_de_extension_para_el_reporte(client, secret, monkeypatch):
    vistos = []
    monkeypatch.setitem(vapi_webhook.HANDLERS, "end-of-call-report", lambda m: vistos.append(copy.deepcopy(m)))
    post(client, load("end_of_call_report"))
    assert vistos and vistos[0]["cost"] == 0.1432
