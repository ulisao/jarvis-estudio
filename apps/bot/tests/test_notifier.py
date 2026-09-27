import json

import httpx
import pytest
import respx

from apps.bot.notifier import TelegramNotifier
from apps.bot.telegram_api import OwnerBot, TelegramError, TelegramNotConfigured
from core.contracts import conformance, registry
from core.contracts.ports import Notifier
from core.contracts.types import Button

from .conftest import API, OWNER


def _payloads(mock, method="sendMessage"):
    return [json.loads(c.request.content) for c in mock.calls if c.request.url.path.endswith(method)]


@pytest.mark.parametrize("check", conformance.NOTIFIER_CHECKS, ids=lambda f: f.__name__)
def test_conformidad(tg_api, check):
    check(TelegramNotifier())
    assert tg_api.calls, "tiene que haber salido por HTTP"
    for payload in _payloads(tg_api):
        assert payload["chat_id"] == OWNER


def test_send_silencioso_con_botones_inline(tg_api):
    msg = TelegramNotifier().send(
        "Brief", buttons=[[Button("Contactar", callback_data="lead:1:contactar"), Button("Maps", url="https://maps.google.com")]]
    )
    assert msg.message_id == 77
    (payload,) = _payloads(tg_api)
    assert payload["disable_notification"] is True
    assert payload["parse_mode"] == "Markdown"
    assert payload["reply_markup"] == {
        "inline_keyboard": [
            [{"text": "Contactar", "callback_data": "lead:1:contactar"}, {"text": "Maps", "url": "https://maps.google.com"}]
        ]
    }


def test_send_urgent_suena_y_arma_botones_de_llamada(tg_api):
    msg = TelegramNotifier().send_urgent("🔴 Quiere hablar ahora: Ana", call_link="tel:+5493472555555")
    (payload,) = _payloads(tg_api)
    assert payload["disable_notification"] is False
    assert "+5493472555555" in payload["text"]  # Telegram lo hace tocable
    rows = payload["reply_markup"]["inline_keyboard"]
    assert rows[0] == [
        {"text": "📞 Llamar", "url": "https://jarvis.example.com/tg/llamar/+5493472555555"},
        {"text": "💬 WhatsApp", "url": "https://wa.me/5493472555555"},
    ]
    assert rows[1] == [{"text": "⏰ Lo llamo después", "callback_data": "llamar_despues:5493472555555"}]
    assert not any(b.get("url", "").startswith("tel:") for row in rows for b in row)
    assert msg.urgent and msg.call_link == "tel:+5493472555555"
    assert msg.text == "🔴 Quiere hablar ahora: Ana\n📞 +5493472555555"
    assert payload["text"] == msg.text


def test_send_urgent_sin_numero_no_lleva_botones(tg_api):
    TelegramNotifier().send_urgent("Algo urgente")
    (payload,) = _payloads(tg_api)
    assert payload["disable_notification"] is False
    assert "reply_markup" not in payload


def test_sin_public_base_https_no_hay_boton_llamar(tg_api, settings):
    settings.PUBLIC_BASE_URL = "http://localhost:8000"
    TelegramNotifier().send_urgent("Urgente", call_link="tel:+5493472555555")
    (payload,) = _payloads(tg_api)
    urls = [b.get("url") for row in payload["reply_markup"]["inline_keyboard"] for b in row]
    assert urls == ["https://wa.me/5493472555555", None]


def test_boton_tel_en_send_se_convierte(tg_api):
    TelegramNotifier().send("x", buttons=[[Button("Llamar", url="tel:+54 9 3472 55-5555")]])
    (payload,) = _payloads(tg_api)
    assert payload["reply_markup"]["inline_keyboard"] == [
        [{"text": "Llamar", "url": "https://jarvis.example.com/tg/llamar/+5493472555555"}]
    ]


def test_markdown_invalido_reintenta_en_texto_plano(tg_settings):
    with respx.mock(base_url=API) as mock:
        route = mock.post("/sendMessage")
        route.side_effect = [
            httpx.Response(400, json={"ok": False, "error_code": 400, "description": "Bad Request: can't parse entities"}),
            httpx.Response(200, json={"ok": True, "result": {"message_id": 5}}),
        ]
        msg = TelegramNotifier().send("Ferretería_El*Tornillo")
    assert msg.message_id == 5
    first, second = (json.loads(c.request.content) for c in route.calls)
    assert "parse_mode" in first and "parse_mode" not in second


def test_error_de_api_se_propaga(tg_settings):
    with respx.mock(base_url=API) as mock:
        mock.post("/sendMessage").respond(403, json={"ok": False, "error_code": 403, "description": "Forbidden: bot was blocked"})
        with pytest.raises(TelegramError) as err:
            TelegramNotifier().send("hola")
    assert err.value.error_code == 403


def test_error_de_red_no_filtra_el_token(tg_settings):
    with respx.mock(base_url=API) as mock:
        mock.post("/sendMessage").mock(side_effect=httpx.ConnectError("boom"))
        with pytest.raises(TelegramError) as err:
            TelegramNotifier().send("hola")
    assert "TEST-TOKEN" not in str(err.value)


def test_sin_config_lanza(settings):
    settings.TELEGRAM_BOT_TOKEN = ""
    with respx.mock() as mock:
        with pytest.raises(TelegramNotConfigured):
            TelegramNotifier().send("hola")
    assert not mock.calls


def test_texto_largo_se_trunca(tg_api):
    TelegramNotifier().send("a" * 5000)
    (payload,) = _payloads(tg_api)
    assert len(payload["text"]) == 4096


def test_cumple_protocol_y_se_puede_registrar(tg_api):
    notifier = TelegramNotifier(bot=OwnerBot())
    assert isinstance(notifier, Notifier)
    with registry.override("notifier", notifier):
        assert registry.get_notifier() is notifier
