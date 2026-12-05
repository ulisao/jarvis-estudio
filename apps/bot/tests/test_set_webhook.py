import json

import pytest
from django.core.management import CommandError, call_command

from .conftest import SECRET


def test_registra_webhook(tg_api):
    call_command("set_telegram_webhook", "--drop-pending")
    (call,) = tg_api.calls
    assert call.request.url.path.endswith("/setWebhook")
    payload = json.loads(call.request.content)
    assert payload == {
        "url": "https://jarvis.example.com/tg/webhook/",  # el secreto va solo en secret_token
        "secret_token": SECRET,
        "allowed_updates": ["message", "callback_query"],
        "drop_pending_updates": True,
    }


@pytest.mark.parametrize(
    "field,value",
    [
        ("TELEGRAM_BOT_TOKEN", ""),
        ("TELEGRAM_WEBHOOK_SECRET", ""),
        ("TELEGRAM_WEBHOOK_SECRET", "corto"),
        ("TELEGRAM_WEBHOOK_SECRET", "con espacios y $ raros 1234567"),
        ("PUBLIC_BASE_URL", "http://localhost:8000"),
    ],
)
def test_config_invalida(tg_api, settings, field, value):
    setattr(settings, field, value)
    with pytest.raises(CommandError):
        call_command("set_telegram_webhook")
    assert tg_api.calls.call_count == 0


def test_no_imprime_el_secreto(tg_api, capsys):
    call_command("set_telegram_webhook")
    out = capsys.readouterr().out
    assert "/tg/webhook/" in out and SECRET not in out


def test_telegram_rechaza(tg_api):
    tg_api.post("/setWebhook").respond(400, json={"ok": False, "error_code": 400, "description": "bad webhook"})
    with pytest.raises(CommandError, match="bad webhook"):
        call_command("set_telegram_webhook")
