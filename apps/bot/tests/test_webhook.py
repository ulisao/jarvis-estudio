import json

import pytest

from apps.bot.testing import callback_update, message_update
from apps.bot.views import SECRET_HEADER

from .conftest import OWNER, SECRET

pytestmark = pytest.mark.urls("apps.bot.tests.urls")

URL = f"/tg/{SECRET}"


def post(client, update, url=URL, secret=SECRET):
    headers = {SECRET_HEADER: secret} if secret is not None else {}
    return client.post(url, data=json.dumps(update), content_type="application/json", headers=headers)


# --- Criterio de aceptación ------------------------------------------------------


def test_mensaje_de_otro_chat_no_genera_respuesta(client, tg_api):
    resp = post(client, message_update("/start", chat_id=999))
    assert resp.status_code == 200
    assert tg_api.calls.call_count == 0


def test_callback_de_otro_chat_no_genera_respuesta(client, tg_api):
    resp = post(client, callback_update("lead:1:contactar", chat_id=999))
    assert resp.status_code == 200
    assert tg_api.calls.call_count == 0


def test_texto_libre_de_otro_chat_no_genera_respuesta(client, tg_api):
    resp = post(client, message_update("hola", chat_id=int(OWNER) + 1))
    assert resp.status_code == 200
    assert tg_api.calls.call_count == 0


def test_sin_owner_configurado_se_ignora_todo(client, tg_api, settings):
    settings.TELEGRAM_OWNER_CHAT_ID = ""
    assert post(client, message_update("/start", chat_id=int(OWNER))).status_code == 200
    assert tg_api.calls.call_count == 0


# --- Owner -----------------------------------------------------------------------


def test_owner_start_responde(client, tg_api):
    resp = post(client, message_update("/start"))
    assert resp.status_code == 200
    (call,) = tg_api.calls
    payload = json.loads(call.request.content)
    assert call.request.url.path.endswith("/sendMessage")
    assert payload["chat_id"] == OWNER and "Jarvis" in payload["text"]


def test_help_lista_comandos(client, tg_api):
    post(client, message_update("/help"))
    payload = json.loads(tg_api.calls.last.request.content)
    assert "/start" in payload["text"] and "/help" in payload["text"]


# --- Seguridad del webhook -------------------------------------------------------


def test_header_invalido_403(client, tg_api):
    assert post(client, message_update("/start"), secret="otro").status_code == 403
    assert post(client, message_update("/start"), secret=None).status_code == 403
    assert tg_api.calls.call_count == 0


def test_path_invalido_404(client, tg_api):
    assert post(client, message_update("/start"), url="/tg/otro_secreto").status_code == 404
    assert tg_api.calls.call_count == 0


def test_sin_secreto_configurado_404(client, tg_api, settings):
    settings.TELEGRAM_WEBHOOK_SECRET = ""
    assert post(client, message_update("/start"), url="/tg/x", secret="").status_code == 404
    assert tg_api.calls.call_count == 0


def test_get_no_permitido(client, tg_settings):
    assert client.get(URL, headers={SECRET_HEADER: SECRET}).status_code == 405


def test_json_invalido_200_sin_respuesta(client, tg_api):
    resp = client.post(URL, data="no-json", content_type="application/json", headers={SECRET_HEADER: SECRET})
    assert resp.status_code == 200
    assert tg_api.calls.call_count == 0


def test_error_en_handler_devuelve_200(client, tg_api, monkeypatch):
    from apps.bot import views

    def boom(update):
        raise RuntimeError("roto")

    monkeypatch.setattr(views.router, "dispatch", boom)
    assert post(client, message_update("/start")).status_code == 200


# --- Página Llamar ---------------------------------------------------------------


def test_pagina_llamar_redirige_a_tel(client):
    resp = client.get("/tg/llamar/+5493472555555")
    assert resp.status_code == 200
    assert b"tel:+5493472555555" in resp.content


def test_pagina_llamar_rechaza_basura(client):
    assert client.get("/tg/llamar/<script>").status_code == 404
