"""4.P2 — Google Calendar con respuestas grabadas (`fixtures/google/`, armadas a mano
con el formato real de OAuth 2.0 y Calendar v3). "Hoy" es jueves 2026-10-01 (Córdoba)."""

import json
import logging
from datetime import datetime, timedelta
from io import StringIO
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx
from django.core.management import CommandError, call_command
from freezegun import freeze_time

from apps.personal import calendar as gcal
from apps.personal.calendar import GoogleCalendar, NotAuthorized, parse_slots
from apps.personal.management.commands.google_calendar_auth import extract_code, extract_state
from apps.personal.models import GoogleCredential
from core.contracts import CalendarPort, conformance, registry

from .google_sim import ACCESS, REFRESH, GoogleSim, configure, load, save_credential

pytestmark = pytest.mark.django_db

CORDOBA = ZoneInfo("America/Argentina/Cordoba")
NOW = "2026-10-01T13:00:00Z"  # jueves 10:00 en Córdoba


def at(day, hour, minute=0):
    return datetime(2026, 10, day, hour, minute, tzinfo=CORDOBA)


@pytest.fixture(autouse=True)
def google_settings(settings):
    configure(settings)


@pytest.fixture(autouse=True)
def frozen():
    with freeze_time(NOW):
        yield


@pytest.fixture
def cred():
    return save_credential()


@pytest.fixture
def cal():
    return GoogleCalendar()


# --- franja -------------------------------------------------------------------------


def test_parse_slots_default():
    (slot,) = parse_slots("1-5 18:00-21:00")
    assert slot.weekdays == frozenset({0, 1, 2, 3, 4})
    assert (slot.start.hour, slot.end.hour) == (18, 21)


def test_parse_slots_varias():
    slots = parse_slots("1,3 09:30-12:00; 6 10:00-13:00")
    assert [sorted(s.weekdays) for s in slots] == [[0, 2], [5]]
    assert slots[0].start.minute == 30


@pytest.mark.parametrize("spec", ["", "lun-vie 18-21", "5-1 18:00-21:00", "1-5 21:00-18:00", "8 10:00-11:00"])
def test_parse_slots_invalidas(spec):
    with pytest.raises(ValueError):
        parse_slots(spec)


def test_slots_invalidas_en_settings_usan_el_default(settings, cal, cred, caplog):
    settings.CALENDAR_SLOTS = "cualquier cosa"
    with GoogleSim():
        assert cal.is_available(at(1, 18))
        assert not cal.is_available(at(3, 18))  # sábado
    assert "CALENDAR_SLOTS inválido" in caplog.text


def test_franja_configurable(settings, cal, cred):
    settings.CALENDAR_SLOTS = "6 10:00-12:00"
    with GoogleSim():
        assert cal.is_available(at(3, 11))
        assert not cal.is_available(at(1, 18))


def test_fuera_de_franja_no_consulta_google(cal, cred):
    with GoogleSim() as g:
        assert not cal.is_available(at(1, 17, 59))
        assert not cal.is_available(at(1, 21))
        assert not cal.is_available(at(4, 19))  # domingo
    assert g.freebusy.call_count == 0


def test_naive_levanta(cal):
    with pytest.raises(ValueError):
        cal.is_available(datetime(2026, 10, 1, 19, 0))


# --- cifrado ------------------------------------------------------------------------


def test_cifrado_ida_y_vuelta():
    token = gcal.encrypt(REFRESH)
    assert REFRESH not in token
    assert gcal.decrypt(token) == REFRESH


def test_cifrado_con_otra_clave_no_descifra(settings):
    token = gcal.encrypt(REFRESH)
    settings.GOOGLE_TOKEN_KEY = "otra-clave"
    with pytest.raises(NotAuthorized, match="descifrar"):
        gcal.decrypt(token)


def test_google_token_key_tiene_prioridad(settings):
    settings.GOOGLE_TOKEN_KEY = "clave-propia"
    token = gcal.encrypt(REFRESH)
    settings.SECRET_KEY = "cambio-el-secret-key"
    assert gcal.decrypt(token) == REFRESH  # no depende de SECRET_KEY


def test_credencial_guardada_cifrada(cred):
    row = GoogleCredential.objects.get(pk=1)
    assert REFRESH not in row.refresh_token_enc and ACCESS not in row.access_token_enc
    assert gcal.decrypt(row.refresh_token_enc) == REFRESH


# --- OAuth / command ----------------------------------------------------------------


def _consent_query():
    return {k: v[0] for k, v in parse_qs(urlsplit(gcal.consent_url()).query).items()}


@pytest.fixture
def pendiente():
    """Paso 1 del comando (la URL de consentimiento): deja el state y el verifier de PKCE."""
    from django.core.cache import cache

    cache.delete(gcal.PENDIENTE_KEY)
    return _consent_query()


def test_consent_url():
    url = gcal.consent_url()
    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == gcal.AUTH_URL
    q = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert q["client_id"] == "123456789012-test.apps.googleusercontent.com"
    assert q["redirect_uri"] == "http://127.0.0.1:8765"
    assert q["access_type"] == "offline" and q["prompt"] == "consent" and q["response_type"] == "code"
    assert q["scope"].split() == list(gcal.SCOPES)
    # state y PKCE (S256): el code de otra sesión o interceptado no sirve
    assert q["code_challenge_method"] == "S256" and len(q["code_challenge"]) == 43
    assert len(q["state"]) >= 20


@respx.mock
def test_el_canje_manda_el_verifier_del_challenge(pendiente):
    import base64
    import hashlib

    route = respx.post(gcal.TOKEN_URL).mock(return_value=httpx.Response(200, json=load("token_exchange")))
    url = f"http://127.0.0.1:8765/?state={pendiente['state']}&code=4/0AVG7fiTESTcode&scope=x"
    call_command("google_calendar_auth", code=url, stdout=StringIO())
    verifier = parse_qs(route.calls.last.request.content.decode())["code_verifier"][0]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert challenge == pendiente["code_challenge"]


@respx.mock
def test_state_que_no_coincide_se_rechaza_sin_canjear(pendiente):
    route = respx.post(gcal.TOKEN_URL).mock(return_value=httpx.Response(200, json=load("token_exchange")))
    with pytest.raises(CommandError, match="state"):
        call_command("google_calendar_auth", code="http://127.0.0.1:8765/?state=otro&code=4/0AVG7fiTESTcode", stdout=StringIO())
    assert not route.called and not GoogleCredential.objects.exists()


@respx.mock
def test_sin_autorizacion_en_curso_no_canjea():
    from django.core.cache import cache

    cache.delete(gcal.PENDIENTE_KEY)
    route = respx.post(gcal.TOKEN_URL).mock(return_value=httpx.Response(200, json=load("token_exchange")))
    with pytest.raises(CommandError, match="en curso"):
        call_command("google_calendar_auth", code="4/0AVG7fiTESTcode", stdout=StringIO())
    assert not route.called


def test_extract_state():
    assert extract_state("http://127.0.0.1:8765/?state=abc123&code=x&scope=y") == "abc123"
    assert extract_state("4/0AVG7fiTESTcode") is None


def test_command_sin_client_id(settings, monkeypatch):
    settings.GOOGLE_OAUTH_CLIENT_ID = ""
    monkeypatch.delenv("GOOGLE_OAUTH_CLIENT_ID", raising=False)
    with pytest.raises(CommandError, match="GOOGLE_OAUTH_CLIENT_ID"):
        call_command("google_calendar_auth", stdout=StringIO())


def test_command_imprime_url():
    out = StringIO()
    call_command("google_calendar_auth", stdout=out)
    assert gcal.AUTH_URL in out.getvalue() and "--code" in out.getvalue()


@pytest.mark.parametrize(
    "value",
    [
        "4/0AVG7fiTESTcode",
        "http://127.0.0.1:8765/?code=4/0AVG7fiTESTcode&scope=https://www.googleapis.com/auth/calendar.events",
        "http://127.0.0.1:8765/?code=4%2F0AVG7fiTESTcode&scope=x",
        "code=4/0AVG7fiTESTcode&scope=x",
    ],
)
def test_extract_code(value):
    assert extract_code(value) == "4/0AVG7fiTESTcode"


def test_extract_code_error():
    with pytest.raises(CommandError, match="access_denied"):
        extract_code("http://127.0.0.1:8765/?error=access_denied")


@respx.mock
def test_command_code_guarda_credencial_cifrada(pendiente):
    route = respx.post(gcal.TOKEN_URL).mock(return_value=httpx.Response(200, json=load("token_exchange")))
    out = StringIO()
    call_command("google_calendar_auth", code="http://127.0.0.1:8765/?code=4/0AVG7fiTESTcode&scope=x", stdout=out)
    assert "autorizado" in out.getvalue()
    sent = parse_qs(route.calls.last.request.content.decode())
    assert sent["grant_type"] == ["authorization_code"] and sent["code"] == ["4/0AVG7fiTESTcode"]
    assert sent["redirect_uri"] == ["http://127.0.0.1:8765"]
    assert sent["client_secret"] == ["GOCSPX-test-secret"]
    row = GoogleCredential.objects.get()
    assert row.pk == 1
    assert gcal.decrypt(row.refresh_token_enc) == "1//0gTEST-refresh-token"
    assert gcal.decrypt(row.access_token_enc) == "ya29.a0AfB_test-access-1"
    assert row.expires_at > datetime.now(CORDOBA) + timedelta(minutes=55)
    assert "calendar.freebusy" in row.scopes


@respx.mock
def test_command_code_reemplaza_la_credencial(cred, pendiente):
    respx.post(gcal.TOKEN_URL).mock(return_value=httpx.Response(200, json=load("token_exchange")))
    call_command("google_calendar_auth", code="4/0AVG7fiTESTcode", stdout=StringIO())
    assert GoogleCredential.objects.count() == 1


@respx.mock
def test_command_code_sin_refresh_token(pendiente):
    body = load("token_exchange")
    del body["refresh_token"]
    respx.post(gcal.TOKEN_URL).mock(return_value=httpx.Response(200, json=body))
    with pytest.raises(CommandError, match="refresh_token"):
        call_command("google_calendar_auth", code="4/0AVG7fiTESTcode", stdout=StringIO())
    assert not GoogleCredential.objects.exists()


@respx.mock
def test_command_code_invalido(pendiente):
    respx.post(gcal.TOKEN_URL).mock(return_value=httpx.Response(400, json=load("token_invalid_grant")))
    with pytest.raises(CommandError, match="invalid_grant"):
        call_command("google_calendar_auth", code="viejo", stdout=StringIO())


def test_command_check(cred):
    out = StringIO()
    with GoogleSim(busy=[(at(1, 18, 30), at(1, 19, 30))]):
        call_command("google_calendar_auth", check=True, stdout=out)
    assert "1 bloque(s)" in out.getvalue()


def test_command_check_sin_credencial():
    with pytest.raises(CommandError, match="sin autorizar"):
        call_command("google_calendar_auth", check=True, stdout=StringIO())


# --- access token -------------------------------------------------------------------


def test_access_token_vigente_no_refresca(cred):
    with GoogleSim() as g:
        assert gcal.access_token() == ACCESS
    assert g.token.call_count == 0


def test_access_token_vencido_se_renueva(cal):
    save_credential(expired=True)
    with GoogleSim() as g:
        assert cal.is_available(at(1, 18))
        sent = parse_qs(g.token.calls.last.request.content.decode())
        assert sent["grant_type"] == ["refresh_token"] and sent["refresh_token"] == [REFRESH]
        assert g.freebusy.calls.last.request.headers["authorization"] == "Bearer ya29.a0AfB_test-access-2"
        row = GoogleCredential.objects.get()
        assert gcal.decrypt(row.access_token_enc) == "ya29.a0AfB_test-access-2"
        assert gcal.decrypt(row.refresh_token_enc) == REFRESH  # sin rotación, queda el mismo
        assert gcal.access_token() == "ya29.a0AfB_test-access-2"
        assert g.token.call_count == 1


def test_401_renueva_y_reintenta(cred, cal):
    with GoogleSim() as g:
        ok = httpx.Response(200, json=load("events_insert"))
        g.events.side_effect = [httpx.Response(401, json={"error": {"code": 401, "message": "Invalid Credentials"}}), ok]
        assert cal.create_event("Llamar a Ana", at(2, 18, 30), 15) == "7h2k9q1m3n5p7r9t1v3x5z7b9d"
        assert g.token.call_count == 1
        assert g.events.calls[1].request.headers["authorization"] == "Bearer ya29.a0AfB_test-access-2"


def test_refresh_revocado_cae_a_la_franja(cal, caplog):
    save_credential(expired=True)
    with GoogleSim() as g:
        g.token.return_value = httpx.Response(400, json=load("token_invalid_grant"))
        with caplog.at_level(logging.WARNING):
            assert cal.is_available(at(1, 18))
    assert "invalid_grant" in caplog.text
    assert g.freebusy.call_count == 0


# --- is_available -------------------------------------------------------------------


def _static_freebusy(g):
    g.freebusy.side_effect = None
    g.freebusy.return_value = httpx.Response(200, json=load("freebusy"))


def test_is_available_con_freebusy_grabado(cred, cal):
    # freebusy.json: jueves 1/10 18:30–19:30 y lunes 5/10 18:00–21:00 ocupados.
    with GoogleSim() as g:
        _static_freebusy(g)
        assert cal.is_available(at(1, 18))
        assert cal.is_available(at(1, 18, 15))  # [18:15, 18:30) no pisa
        assert not cal.is_available(at(1, 18, 20))  # [18:20, 18:35) pisa
        assert not cal.is_available(at(1, 18, 30))
        assert not cal.is_available(at(1, 19, 15))
        assert cal.is_available(at(1, 19, 30))
        assert cal.is_available(at(2, 18))
        assert not cal.is_available(at(5, 19))
        assert cal.is_available(at(6, 19))
    assert g.freebusy.call_count == 1  # una sola consulta para toda la ventana


def test_freebusy_pide_ventana_grande(cred, cal):
    with GoogleSim() as g:
        cal.is_available(at(1, 19))
        body = json.loads(g.freebusy.calls.last.request.content)
        assert g.freebusy.calls.last.request.headers["authorization"] == f"Bearer {ACCESS}"
    assert body["timeMin"] == "2026-10-01T00:00:00-03:00"
    assert body["timeMax"] == "2026-10-16T00:00:00-03:00"
    assert body["timeZone"] == "America/Argentina/Cordoba"
    assert body["items"] == [{"id": "primary"}]


def test_fuera_de_la_ventana_vuelve_a_consultar(cred, cal):
    with GoogleSim() as g:
        cal.is_available(at(1, 19))
        cal.is_available(at(15, 19))
        assert g.freebusy.call_count == 1
        cal.is_available(at(16, 19))
        assert g.freebusy.call_count == 2


def test_cache_vence(cred, cal, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(gcal._time, "monotonic", lambda: clock[0])
    with GoogleSim() as g:
        cal.is_available(at(1, 19))
        clock[0] += gcal.BUSY_TTL - 1
        cal.is_available(at(1, 19))
        assert g.freebusy.call_count == 1
        clock[0] += 2
        cal.is_available(at(1, 19))
        assert g.freebusy.call_count == 2


def test_sin_credencial_cae_a_la_franja(cal, caplog):
    with GoogleSim() as g, caplog.at_level(logging.WARNING):
        assert cal.is_available(at(1, 19))
        assert not cal.is_available(at(3, 19))
    assert "sin autorizar" in caplog.text
    assert g.freebusy.call_count == 0


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, json=load("freebusy_not_found")),
        httpx.Response(403, json=load("api_error_403")),
        httpx.Response(500, text="Backend Error"),
        httpx.ConnectTimeout("timeout"),
    ],
    ids=["notFound", "403", "500", "timeout"],
)
def test_google_falla_cae_a_la_franja_y_no_insiste(cred, cal, caplog, response):
    with GoogleSim() as g, caplog.at_level(logging.WARNING):
        g.freebusy.side_effect = [response]
        assert cal.is_available(at(1, 18, 30))
        assert cal.is_available(at(1, 19))
        assert g.freebusy.call_count == 1  # el fallo también se cachea (FAIL_TTL)
    assert "uso solo la franja" in caplog.text


# --- create_event -------------------------------------------------------------------


def test_create_event(cred, cal):
    with GoogleSim() as g:
        g.events.side_effect = None
        g.events.return_value = httpx.Response(200, json=load("events_insert"))
        event_id = cal.create_event("Llamar a Ana", datetime(2026, 10, 2, 21, 30, tzinfo=ZoneInfo("UTC")), 15)
        req = g.events.calls.last.request
    assert event_id == "7h2k9q1m3n5p7r9t1v3x5z7b9d"
    assert req.headers["authorization"] == f"Bearer {ACCESS}"
    assert json.loads(req.content) == {
        "summary": "Llamar a Ana",
        "start": {"dateTime": "2026-10-02T18:30:00-03:00", "timeZone": "America/Argentina/Cordoba"},
        "end": {"dateTime": "2026-10-02T18:45:00-03:00", "timeZone": "America/Argentina/Cordoba"},
    }


def test_create_event_invalida_la_cache(cred, cal):
    with GoogleSim() as g:
        assert cal.is_available(at(2, 18, 30))
        cal.create_event("Llamar a Ana", at(2, 18, 30), 15)
        assert not cal.is_available(at(2, 18, 30))
        assert g.freebusy.call_count == 2


def test_create_event_calendar_id_propio(settings, cred, cal):
    settings.GOOGLE_CALENDAR_ID = "abc123@group.calendar.google.com"
    with respx.mock:
        route = respx.post(f"{gcal.API}/calendars/abc123%40group.calendar.google.com/events").mock(
            return_value=httpx.Response(200, json=load("events_insert"))
        )
        cal.create_event("Llamar a Ana", at(2, 18, 30), 15)
    assert route.called


def test_create_event_sin_credencial(cal):
    with GoogleSim() as g:
        with pytest.raises(NotAuthorized, match="google_calendar_auth"):
            cal.create_event("Llamar a Ana", at(2, 18, 30), 15)
    assert g.events.call_count == 0


def test_create_event_error_de_google(cred, cal):
    with GoogleSim() as g:
        g.events.side_effect = [httpx.Response(403, json=load("api_error_403"))]
        with pytest.raises(gcal.CalendarError, match="insufficient authentication scopes"):
            cal.create_event("Llamar a Ana", at(2, 18, 30), 15)


# --- contrato y registro ------------------------------------------------------------


@pytest.mark.parametrize("check", conformance.CALENDAR_CHECKS, ids=lambda c: c.__name__)
def test_conformidad(check, cred):
    with GoogleSim():
        check(GoogleCalendar())


def test_registry_con_dotted_path(settings):
    settings.JARVIS_PORTS = {"calendar": "apps.personal.calendar.GoogleCalendar"}
    registry.reset()
    try:
        cal = registry.get_calendar()
        assert isinstance(cal, GoogleCalendar) and isinstance(cal, CalendarPort)
    finally:
        registry.reset()


def test_http_sin_mockear_no_sale(cred, cal):
    """Guardia: con el router de los tests, una URL no prevista falla (nunca sale a internet)."""
    with GoogleSim(), pytest.raises(Exception):
        httpx.get("https://www.googleapis.com/calendar/v3/users/me/calendarList")

