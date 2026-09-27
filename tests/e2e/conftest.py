"""Fixtures de la integración de Fase 1 (1.Q).

Todo corre con las implementaciones **reales** enchufadas en el registry
(`DjangoLeadRepository`, `AnthropicLLMClient`, `TelegramNotifier`) y con todo el
HTTP externo mockeado por respx (`assert_all_mocked=True`): Google Places, la web
de los leads, la Batch API de Anthropic y la Bot API de Telegram. Nada sale a la red.
"""

from __future__ import annotations

import itertools
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from django.core.cache import cache

from apps.leads.models import SearchTarget
from core.contracts import registry

FIX = Path(__file__).parent / "fixtures"

TOKEN = "123456:TEST-TOKEN-E2E"
OWNER = "4242"
SECRET = "e2e_secret_0123456789abcdef"
TG_API = f"https://api.telegram.org/bot{TOKEN}"
PLACES_SEARCH = "https://places.googleapis.com/v1/places:searchText"
BATCHES = "https://api.anthropic.com/v1/messages/batches"
TORNILLO_WEB = "http://ferreteriaeltornillo.example/"
RUBRO, LOCALIDAD = "ferretería", "Marcos Juárez, Córdoba"

REAL_PORTS = {
    "lead_repository": "apps.leads.repository.DjangoLeadRepository",
    "llm_client": "apps.llm.client.AnthropicLLMClient",
    "notifier": "apps.bot.notifier.TelegramNotifier",
}

# Web vieja: sin viewport, sin WhatsApp, footer 2016.
OLD_PAGE = (
    "<html><head><title>Ferretería El Tornillo</title></head><body>"
    "<h1>Bienvenidos</h1><footer>© 2016 Ferretería El Tornillo</footer></body></html>"
)

# Respuesta del "modelo" por nombre de lead (el resto sale de la fixture de 1.I2).
ANSWERS = {
    "Ferretería La Tuerca": {"score": 88, "motivo": "Sin web, 4,2 con 23 reseñas", "servicio_sugerido": "landing"},
    "Ferretería El Tornillo": {
        "score": 70,
        "motivo": "Web de 2016 sin versión celular ni HTTPS",
        "servicio_sugerido": "landing",
    },
    "Corralón y Ferretería Ruta 9": {
        "score": 30,
        "motivo": "Sin web pero sin reseñas ni teléfono",
        "servicio_sugerido": "ninguno",
    },
}


def fixture_json(name: str) -> Any:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def fixture_results() -> list[dict[str, Any]]:
    """Líneas de `results.jsonl` (formato real de la Batch API, grabado a mano en 1.I2)."""
    lines = (FIX / "results.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


@pytest.fixture
def real_ports(db, settings):
    """Implementaciones reales en el registry + claves falsas + un solo SearchTarget activo."""
    settings.JARVIS_PORTS = dict(REAL_PORTS)
    settings.GOOGLE_PLACES_KEY = "test"
    settings.ANTHROPIC_API_KEY = "test"
    settings.TELEGRAM_BOT_TOKEN = TOKEN
    settings.TELEGRAM_OWNER_CHAT_ID = OWNER
    settings.TELEGRAM_WEBHOOK_SECRET = SECRET
    settings.PLACES_MONTHLY_REQUEST_LIMIT = 900
    settings.PLACES_MAX_PAGES = 1
    SearchTarget.objects.update(activo=False)
    SearchTarget.objects.filter(rubro=RUBRO, localidad=LOCALIDAD).update(activo=True)
    assert SearchTarget.objects.filter(activo=True).count() == 1
    cache.clear()
    registry.reset()
    yield settings
    registry.reset()
    cache.clear()


class Telegram:
    """Bot API falsa: guarda el payload JSON de cada método llamado."""

    def __init__(self, mock: respx.MockRouter) -> None:
        self.mock = mock
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self._ids = itertools.count(500)
        self.any = mock.route(host="api.telegram.org").mock(side_effect=self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        assert request.url.path.startswith(f"/bot{TOKEN}/"), request.url.path
        payload = json.loads(request.content or b"{}")
        self.calls.append((method, payload))
        if method == "sendMessage":
            result: Any = {
                "message_id": next(self._ids),
                "date": 1790000000,
                "chat": {"id": int(OWNER), "type": "private"},
                "text": payload.get("text", ""),
            }
            if "reply_markup" in payload:
                result["reply_markup"] = payload["reply_markup"]
        else:
            result = True
        return httpx.Response(200, json={"ok": True, "result": result})

    def of(self, method: str) -> list[dict[str, Any]]:
        return [payload for name, payload in self.calls if name == method]


class AnthropicBatches:
    """Batch API falsa a nivel HTTP (el SDK real habla con respx).

    - `POST /v1/messages/batches` guarda los requests y devuelve `batch_created.json`.
    - `GET /v1/messages/batches/<id>`: `in_progress` las primeras `pending_polls` veces,
      después `batch_ended.json`.
    - `GET .../results`: JSONL con el `usage` de `results.jsonl` (una línea por request,
      en orden) y el texto de `ANSWERS` según el nombre del lead.
    """

    def __init__(self, mock: respx.MockRouter, pending_polls: int = 1) -> None:
        created = fixture_json("batch_created.json")
        self.batch_id = created["id"]
        self.pending_polls = pending_polls
        self.polls = 0
        self.requests: list[dict[str, Any]] = []
        self.create = mock.post(BATCHES).mock(side_effect=self._create)
        self.results = mock.get(f"{BATCHES}/{self.batch_id}/results").mock(side_effect=self._results)
        self.retrieve = mock.get(f"{BATCHES}/{self.batch_id}").mock(side_effect=self._retrieve)

    def _create(self, request: httpx.Request) -> httpx.Response:
        assert request.headers.get("x-api-key") == "test"
        self.requests = json.loads(request.content)["requests"]
        return httpx.Response(200, json=fixture_json("batch_created.json"))

    def _retrieve(self, request: httpx.Request) -> httpx.Response:
        self.polls += 1
        name = "batch_ended.json" if self.polls > self.pending_polls else "batch_created.json"
        return httpx.Response(200, json=fixture_json(name))

    def _results(self, request: httpx.Request) -> httpx.Response:
        base = fixture_results()
        assert len(self.requests) <= len(base), "faltan líneas de usage en results.jsonl"
        lines = []
        for req, line in zip(self.requests, base):
            lead = json.loads(req["params"]["messages"][0]["content"])
            line = json.loads(json.dumps(line))
            line["custom_id"] = req["custom_id"]
            line["result"]["message"]["content"][0]["text"] = json.dumps(ANSWERS[lead["nombre"]], ensure_ascii=False)
            lines.append(json.dumps(line, ensure_ascii=False))
        return httpx.Response(200, content="\n".join(lines).encode("utf-8"))

    def usage_of_sent(self) -> list[dict[str, int]]:
        """El `usage` de las líneas de la fixture que se devolvieron (una por request)."""
        return [line["result"]["message"]["usage"] for line in fixture_results()[: len(self.requests)]]


@pytest.fixture
def http_mock():
    """respx con `assert_all_mocked=True`: cualquier request sin ruta falla."""
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as mock:
        yield mock


@pytest.fixture
def telegram(http_mock):
    return Telegram(http_mock)


@pytest.fixture
def anthropic_api(http_mock):
    return AnthropicBatches(http_mock)


@pytest.fixture
def places_api(http_mock):
    fixture = fixture_json("places_text_search.json")

    def search(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("x-goog-api-key") == "test"
        assert json.loads(request.content)["textQuery"] == f"{RUBRO} en {LOCALIDAD}"
        return httpx.Response(200, json=fixture)

    route = http_mock.post(PLACES_SEARCH).mock(side_effect=search)
    http_mock.get(TORNILLO_WEB).mock(return_value=httpx.Response(200, html=OLD_PAGE))
    return route


def owner_callback(data: str, message: dict[str, Any], *, chat_id: str | int = OWNER) -> dict[str, Any]:
    """Update `callback_query` como lo manda Telegram: con el mensaje original (y su teclado)."""
    return {
        "update_id": 900001,
        "callback_query": {
            "id": "cbq-1",
            "from": {"id": int(chat_id), "is_bot": False, "first_name": "Ulises"},
            "chat_instance": "1",
            "data": data,
            "message": {**message, "chat": {"id": int(chat_id), "type": "private"}},
        },
    }


def owner_command(text: str, *, chat_id: str | int = OWNER) -> dict[str, Any]:
    return {
        "update_id": 900002,
        "message": {
            "message_id": 9001,
            "date": 1790000100,
            "chat": {"id": int(chat_id), "type": "private"},
            "from": {"id": int(chat_id), "is_bot": False, "first_name": "Ulises"},
            "text": text,
        },
    }


def post_webhook(client, update: dict[str, Any], *, secret: str = SECRET):
    return client.post(
        f"/tg/{SECRET}",
        data=json.dumps(update),
        content_type="application/json",
        headers={"X-Telegram-Bot-Api-Secret-Token": secret},
    )


# --- Fase 2 (2.Q): voz ------------------------------------------------------------

VOICE_FIX = Path(__file__).resolve().parents[2] / "apps" / "voice" / "tests" / "fixtures"
VAPI_SECRET = "e2e_vapi_secret_0123456789"
PUBLIC_BASE = "https://jarvis.example.com"
VOICE_PORTS = {**REAL_PORTS, "call_log": "apps.voice.call_log.DjangoCallLog"}


def voice_fixture(name: str) -> dict[str, Any]:
    """Fixtures grabadas de 2.V2/2.V3 (formato real de Vapi)."""
    return json.loads((VOICE_FIX / name).read_text(encoding="utf-8"))


@pytest.fixture
def voice_ports(real_ports):
    """`real_ports` + `DjangoCallLog` + secreto del webhook de Vapi. El calendario
    sigue fake (4.P2 va en paralelo)."""
    real_ports.JARVIS_PORTS = dict(VOICE_PORTS)
    real_ports.VAPI_WEBHOOK_SECRET = VAPI_SECRET
    real_ports.PUBLIC_BASE_URL = PUBLIC_BASE
    real_ports.VAPI_PUBLIC_KEY = "pk-e2e-publica"
    real_ports.VAPI_ASSISTANT_ID = "asst-e2e"
    real_ports.VOICE_WHATSAPP_URL = "https://wa.me/5493472000000"
    registry.reset()
    return real_ports


class SendTaskSpy:
    """Reemplaza `current_app` en `apps.voice.report`: `send_task` no corre en eager,
    así que se anota y se ejecuta la tarea real registrada con los mismos args."""

    def __init__(self) -> None:
        from celery import current_app

        self.app = current_app
        self.sent: list[tuple[str, list[Any], dict[str, Any]]] = []
        self.results: list[Any] = []

    def send_task(self, name: str, args=None, kwargs=None, **options):
        args, kwargs = list(args or []), dict(kwargs or {})
        json.dumps([args, kwargs])  # lo que viaja por el broker tiene que ser JSON
        self.sent.append((name, args, kwargs))
        result = self.app.tasks[name].apply(args=args, kwargs=kwargs)
        self.results.append(result.get())
        return result


@pytest.fixture
def send_task(monkeypatch):
    spy = SendTaskSpy()
    monkeypatch.setattr("apps.voice.report.current_app", spy)
    return spy


def post_vapi(client, payload: dict[str, Any], *, secret: str | None = VAPI_SECRET):
    headers = {"X-Vapi-Secret": secret} if secret is not None else {}
    return client.post(
        "/voice/webhook", data=json.dumps(payload), content_type="application/json", headers=headers
    )
