import json
from io import StringIO

import httpx
import pytest
import respx
from django.core.management import CommandError, call_command

from apps.voice import assistant
from apps.voice.models import VapiAssistant

API = "https://api.vapi.ai"
KEY = "vapi-test-private-key"
SECRET = "webhook-secret-123"
BASE = "https://jarvis.example.com"
FIRST = (
    "Hola, soy el asistente automático del estudio de Ulises. "
    "Esta conversación puede quedar grabada. ¿En qué te puedo ayudar?"
)


@pytest.fixture
def vapi_settings(settings):
    settings.VAPI_PRIVATE_KEY = KEY
    settings.VAPI_WEBHOOK_SECRET = SECRET
    settings.PUBLIC_BASE_URL = BASE
    return settings


@pytest.fixture
def vapi():
    with respx.mock(base_url=API, assert_all_called=False) as mock:
        yield mock


def run(*args):
    out = StringIO()
    call_command("sync_vapi_assistant", *args, stdout=out, stderr=StringIO())
    return out.getvalue()


# --- contenido de la config -------------------------------------------------


def test_config_requisitos_2v1(vapi_settings):
    raw = assistant.load_raw()
    assert raw["firstMessage"] == FIRST
    assert raw["firstMessageMode"] == "assistant-speaks-first"
    assert raw["maxDurationSeconds"] == 300
    assert raw["silenceTimeoutSeconds"] == 20
    assert raw["transcriber"]["language"] == "es"
    assert raw["voice"]["voiceId"].startswith("es-")
    assert raw["model"]["provider"] == "anthropic"
    assert "haiku" in raw["model"]["model"]
    assert {"end-of-call-report", "tool-calls"} <= set(raw["serverMessages"])


def test_tools_para_2v2():
    tools = {
        t["function"]["name"]: t
        for t in assistant.load_raw()["model"]["tools"]
        if t["type"] == "function"
    }
    assert set(tools) == {"check_availability", "request_human_now", "schedule_callback"}
    assert tools["check_availability"]["function"]["parameters"]["required"] == []
    assert tools["request_human_now"]["function"]["parameters"]["required"] == ["nombre", "negocio", "telefono"]
    assert tools["schedule_callback"]["function"]["parameters"]["required"] == ["nombre", "telefono", "cuando"]
    for t in tools.values():
        assert t["server"]["url"] == "${PUBLIC_BASE_URL}/voice/webhook"


def test_build_config_resuelve_placeholders(vapi_settings):
    vapi_settings.PUBLIC_BASE_URL = BASE + "/"
    config = assistant.build_config()
    blob = json.dumps(config, ensure_ascii=False)
    assert "${" not in blob
    assert config["server"]["url"] == f"{BASE}/voice/webhook"
    assert config["server"]["headers"]["X-Vapi-Secret"] == SECRET
    prompt = config["model"]["messages"][0]
    assert prompt["role"] == "system"
    assert prompt["content"] == assistant.system_prompt()
    assert "Ulises te lo confirma" in prompt["content"]
    assert "request_human_now" in prompt["content"]


def test_sin_secreto_saca_headers(vapi_settings):
    vapi_settings.VAPI_WEBHOOK_SECRET = ""
    config = assistant.build_config()
    assert "headers" not in config["server"]
    assert "X-Vapi-Secret" not in json.dumps(config)


def test_placeholder_desconocido():
    with pytest.raises(assistant.AssistantConfigError):
        assistant.build_config({"name": "x", "foo": "${NO_EXISTE}"})


# --- comando ----------------------------------------------------------------


@pytest.mark.django_db
def test_sin_clave_error_sin_request(vapi_settings, vapi):
    vapi_settings.VAPI_PRIVATE_KEY = ""
    with pytest.raises(CommandError, match="VAPI_PRIVATE_KEY"):
        run()
    assert not vapi.calls


@pytest.mark.django_db
def test_base_url_no_https(vapi_settings, vapi):
    vapi_settings.PUBLIC_BASE_URL = "http://localhost:8000"
    with pytest.raises(CommandError, match="https"):
        run()
    assert not vapi.calls


@pytest.mark.django_db
def test_dry_run_imprime_sin_requests(vapi_settings, vapi):
    vapi_settings.VAPI_PRIVATE_KEY = ""
    out = run("--dry-run")
    printed = json.loads(out)
    assert printed["firstMessage"] == FIRST
    assert printed["server"]["url"] == f"{BASE}/voice/webhook"
    assert printed["server"]["headers"]["X-Vapi-Secret"] == "***"
    assert SECRET not in out
    assert not vapi.calls
    assert not VapiAssistant.objects.exists()


@pytest.mark.django_db
def test_crea_si_no_existe(vapi_settings, vapi):
    listing = vapi.get("/assistant").respond(json=[{"id": "otro", "name": "Otro asistente"}])
    create = vapi.post("/assistant").respond(201, json={"id": "asst_1", "name": "Jarvis Estudio"})
    out = run()
    assert "creado" in out
    assert listing.called and create.call_count == 1
    req = create.calls.last.request
    assert req.headers["Authorization"] == f"Bearer {KEY}"
    body = json.loads(req.content)
    assert body["name"] == "Jarvis Estudio"
    assert body["firstMessage"] == FIRST
    assert body["model"]["messages"][0]["content"] == assistant.system_prompt()
    rec = VapiAssistant.objects.get(name="Jarvis Estudio")
    assert rec.vapi_id == "asst_1"
    assert rec.config_hash == assistant.config_hash(assistant.build_config())


@pytest.mark.django_db
def test_actualiza_si_existe_en_vapi(vapi_settings, vapi):
    vapi.get("/assistant").respond(json=[{"id": "asst_9", "name": "Jarvis Estudio"}])
    create = vapi.post("/assistant").respond(201, json={"id": "nuevo"})
    patch = vapi.patch("/assistant/asst_9").respond(json={"id": "asst_9"})
    out = run()
    assert "actualizado" in out
    assert patch.call_count == 1 and not create.called
    assert VapiAssistant.objects.get().vapi_id == "asst_9"


@pytest.mark.django_db
def test_sin_cambios_no_hace_nada(vapi_settings, vapi):
    vapi.get("/assistant").respond(json=[])
    vapi.post("/assistant").respond(201, json={"id": "asst_1"})
    run()
    calls_before = len(vapi.calls)
    out = run()
    assert "Sin cambios" in out
    assert len(vapi.calls) == calls_before


@pytest.mark.django_db
def test_cambio_de_config_actualiza_por_id_guardado(vapi_settings, vapi):
    listing = vapi.get("/assistant").respond(json=[])
    vapi.post("/assistant").respond(201, json={"id": "asst_1"})
    run()
    vapi_settings.PUBLIC_BASE_URL = "https://otro.example.com"
    patch = vapi.patch("/assistant/asst_1").respond(json={"id": "asst_1"})
    out = run()
    assert "actualizado" in out
    assert patch.call_count == 1
    assert listing.call_count == 1  # la segunda vez no lista: usa el id guardado
    body = json.loads(patch.calls.last.request.content)
    assert body["server"]["url"] == "https://otro.example.com/voice/webhook"


@pytest.mark.django_db
def test_force_sube_aunque_no_cambie(vapi_settings, vapi):
    vapi.get("/assistant").respond(json=[])
    vapi.post("/assistant").respond(201, json={"id": "asst_1"})
    run()
    patch = vapi.patch("/assistant/asst_1").respond(json={"id": "asst_1"})
    run("--force")
    assert patch.call_count == 1


@pytest.mark.django_db
def test_id_guardado_borrado_en_vapi_recrea(vapi_settings, vapi):
    VapiAssistant.objects.create(
        name="Jarvis Estudio", vapi_id="viejo", config_hash="x", synced_at="2026-01-01T00:00Z"
    )
    vapi.patch("/assistant/viejo").respond(404, json={"message": "Not Found"})
    vapi.get("/assistant").respond(json=[])
    create = vapi.post("/assistant").respond(201, json={"id": "asst_2"})
    out = run()
    assert "creado" in out and create.called
    assert VapiAssistant.objects.get().vapi_id == "asst_2"


@pytest.mark.django_db
def test_error_de_api(vapi_settings, vapi):
    vapi.get("/assistant").respond(json=[])
    vapi.post("/assistant").respond(400, json={"message": ["property foo should not exist"]})
    with pytest.raises(CommandError, match="400"):
        run()
    assert not VapiAssistant.objects.exists()


@pytest.mark.django_db
def test_error_de_red(vapi_settings, vapi):
    vapi.get("/assistant").mock(side_effect=httpx.ConnectError("boom"))
    with pytest.raises(CommandError, match="Vapi"):
        run()
