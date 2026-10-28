import json

import pytest

from apps.bot.testing import callback_update, message_update
from apps.bot.views import SECRET_HEADER

from .conftest import OWNER, SECRET

pytestmark = pytest.mark.urls("apps.bot.tests.urls")

URL = "/tg/webhook/"  # fija: el secreto va solo en el header
LEGACY = f"/tg/{SECRET}"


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
    assert payload["chat_id"] == OWNER and "Ulisao" in payload["text"]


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
    assert post(client, message_update("/start"), secret="").status_code == 404
    assert tg_api.calls.call_count == 0


def test_ruta_vieja_con_el_secreto_sigue_andando_con_el_header(client, tg_api):
    # mientras no se vuelva a correr set_telegram_webhook; sin el header no pasa
    assert post(client, message_update("/start"), url=LEGACY).status_code == 200
    assert tg_api.calls.call_count == 1
    assert post(client, message_update("/start"), url=LEGACY, secret=None).status_code == 403
    assert tg_api.calls.call_count == 1


def test_update_repetido_se_procesa_una_sola_vez(client, tg_api):
    update = message_update("/start")
    assert post(client, update).status_code == 200
    assert post(client, update).status_code == 200  # reintento o replay
    assert tg_api.calls.call_count == 1


def test_callback_repetido_se_procesa_una_sola_vez(client, tg_api):
    update = callback_update("nada:1")
    post(client, update)
    post(client, update)
    assert len([c for c in tg_api.calls if c.request.url.path.endswith("/answerCallbackQuery")]) == 1


def test_mensaje_del_owner_en_un_grupo_se_ignora(client, tg_api):
    update = message_update("/start", chat={"id": int(OWNER), "type": "group"})
    assert post(client, update).status_code == 200
    assert tg_api.calls.call_count == 0


def test_callback_desde_un_grupo_se_ignora(client, tg_api):
    update = callback_update("nada:1")
    update["callback_query"]["message"]["chat"]["type"] = "supergroup"
    post(client, update)
    assert tg_api.calls.call_count == 0


def test_mensaje_de_otro_usuario_en_el_chat_del_owner_se_ignora(client, tg_api):
    update = message_update("/start", **{"from": {"id": 999, "is_bot": False, "first_name": "X"}})
    assert post(client, update).status_code == 200
    assert tg_api.calls.call_count == 0


def test_mensaje_editado_se_ignora(client, tg_api):
    update = message_update("/start")
    update["edited_message"] = update.pop("message")
    assert post(client, update).status_code == 200
    assert tg_api.calls.call_count == 0


def test_texto_libre_en_un_grupo_no_se_encola(client, tg_api):
    from unittest import mock

    with mock.patch("apps.bot.tasks.process_natural_text.delay") as delay:
        post(client, message_update("hola", chat={"id": int(OWNER), "type": "group"}))
    delay.assert_not_called()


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


# --- Lenguaje natural fuera del request (4.T3) ---------------------------------------


def test_texto_libre_se_encola_y_no_llama_al_llm(client, tg_api):
    from unittest import mock

    from core.contracts import registry
    from core.contracts.fakes import FakeLLMClient

    llm = FakeLLMClient()
    update = message_update("recordame algo")
    with mock.patch("apps.bot.tasks.process_natural_text.delay") as delay, registry.override("llm_client", llm):
        resp = post(client, update)
    assert resp.status_code == 200
    msg = update["message"]
    delay.assert_called_once_with(update["update_id"], int(OWNER), msg["message_id"], "recordame algo")
    assert llm.calls == []
    assert tg_api.calls.call_count == 0


def test_comando_no_se_encola(client, tg_api):
    from unittest import mock

    with mock.patch("apps.bot.tasks.process_natural_text.delay") as delay:
        post(client, message_update("/start"))
    delay.assert_not_called()


def test_texto_de_otro_chat_no_se_encola(client, tg_api):
    from unittest import mock

    with mock.patch("apps.bot.tasks.process_natural_text.delay") as delay:
        post(client, message_update("hola", chat_id=999))
    delay.assert_not_called()


def test_falla_al_encolar_responde_200(client, tg_api):
    from unittest import mock

    with mock.patch("apps.bot.tasks.process_natural_text.delay", side_effect=RuntimeError("redis caído")):
        assert post(client, message_update("hola")).status_code == 200
