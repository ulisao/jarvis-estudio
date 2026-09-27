"""`GET /voice/status` para el widget (2.V2 → 2.V4)."""

from datetime import datetime, timezone

import pytest
from freezegun import freeze_time

from core import costs

from apps.voice.models import VapiAssistant

pytestmark = [pytest.mark.django_db, pytest.mark.urls("apps.voice.tests.urls")]

URL = "/voice/status"


@pytest.fixture(autouse=True)
def frozen():
    with freeze_time("2026-10-01T13:00:00Z"):
        yield


@pytest.fixture
def configured(settings):
    settings.VAPI_PUBLIC_KEY = "pk-test-publica"
    settings.VOICE_WHATSAPP_URL = "https://wa.me/5493472000000"
    VapiAssistant.objects.create(
        name="Jarvis Estudio", vapi_id="asst-123", config_hash="x", synced_at=datetime.now(timezone.utc)
    )
    return settings


def test_habilitado(client, configured):
    resp = client.get(URL)
    assert resp.status_code == 200
    assert resp.json() == {
        "enabled": True,
        "reason": "ok",
        "whatsapp_url": "https://wa.me/5493472000000",
        "public_key": "pk-test-publica",
        "assistant_id": "asst-123",
    }
    assert resp["Cache-Control"] == "no-store"


def test_presupuesto_cortado(client, configured):
    costs.track("vapi", "llamadas", "9")
    data = client.get(URL).json()
    assert data["enabled"] is False and data["reason"] == "presupuesto"
    assert data["whatsapp_url"] == "https://wa.me/5493472000000"
    assert data["public_key"] == "" and data["assistant_id"] == ""


def test_cerca_del_corte_no_alcanza_para_una_llamada(client, configured):
    costs.track("anthropic:haiku", "varios", "8.45")  # 8.45 + 0.60 >= 9
    assert client.get(URL).json()["reason"] == "presupuesto"


def test_gasto_del_mes_anterior_no_cuenta(client, configured):
    with freeze_time("2026-09-20T12:00:00Z"):
        costs.track("vapi", "llamadas", "9")
    assert client.get(URL).json()["enabled"] is True


def test_sin_clave_publica(client, configured):
    configured.VAPI_PUBLIC_KEY = ""
    data = client.get(URL).json()
    assert data["enabled"] is False and data["reason"] == "sin_configurar"


def test_sin_asistente_usa_setting(client, configured):
    VapiAssistant.objects.all().delete()
    assert client.get(URL).json()["reason"] == "sin_configurar"
    configured.VAPI_ASSISTANT_ID = "asst-env"
    assert client.get(URL).json()["assistant_id"] == "asst-env"


def test_cors_solo_origen_configurado(client, configured):
    configured.VOICE_WIDGET_ORIGINS = ["https://estudio.example.com"]
    ok = client.get(URL, HTTP_ORIGIN="https://estudio.example.com")
    assert ok["Access-Control-Allow-Origin"] == "https://estudio.example.com"
    otro = client.get(URL, HTTP_ORIGIN="https://malo.example.com")
    assert "Access-Control-Allow-Origin" not in otro


def test_cors_string_separado_por_comas_y_preflight(client, configured):
    configured.VOICE_WIDGET_ORIGINS = "https://a.example.com, https://estudio.example.com/"
    resp = client.options(URL, HTTP_ORIGIN="https://estudio.example.com")
    assert resp.status_code == 204
    assert resp["Access-Control-Allow-Origin"] == "https://estudio.example.com"


def test_sin_origenes_no_hay_cors(client, configured):
    resp = client.get(URL, HTTP_ORIGIN="https://estudio.example.com")
    assert "Access-Control-Allow-Origin" not in resp


def test_post_no_permitido(client, configured):
    assert client.post(URL).status_code == 405
