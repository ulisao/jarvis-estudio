import pytest

from apps.bot.router import Router, parse_update
from apps.bot.testing import FakeOwnerBot, callback_update, message_update
from core.contracts.types import Button


@pytest.fixture
def r():
    return Router()


def test_parse_comando_con_bot_y_args(tg_settings):
    inc = parse_update(message_update("/Lead@JarvisBot ferretería tornillo"))
    assert (inc.kind, inc.command, inc.args) == ("command", "lead", "ferretería tornillo")


def test_comando_registrado_recibe_args(r, tg_settings):
    got = []

    @r.command("nota", "Agrega una nota")
    def nota(ctx):
        got.append(ctx.args)
        ctx.reply("ok", buttons=[[Button("Ver", callback_data="lead:1:ver")]])

    bot = FakeOwnerBot()
    assert r.dispatch(message_update("/nota 12 le interesa"), bot=bot)
    assert got == ["12 le interesa"]
    assert bot.sent[-1]["text"] == "ok" and bot.sent[-1]["buttons"][0][0].callback_data == "lead:1:ver"


def test_comando_desconocido(r, tg_settings):
    bot = FakeOwnerBot()
    r.dispatch(message_update("/nada"), bot=bot)
    assert "/nada" in bot.sent[-1]["text"]


def test_otro_chat_ignorado_sin_tocar_el_bot(r, tg_settings):
    called = []
    r.command("start")(lambda ctx: called.append(1))
    bot = FakeOwnerBot()
    assert r.dispatch(message_update("/start", chat_id=1), bot=bot) is False
    assert not called and not bot.sent and not bot.answered


def test_callback_gana_prefijo_mas_largo_y_se_autoresponde(r, tg_settings):
    got = []
    r.callback("lead:")(lambda ctx: got.append(("lead", ctx.callback_data)))
    r.callback("lead:brief:")(lambda ctx: (got.append(("brief", ctx.callback_data)), ctx.edit("hecho")))
    bot = FakeOwnerBot()
    r.dispatch(callback_update("lead:brief:3:contactar", message_id=9), bot=bot)
    assert got == [("brief", "lead:brief:3:contactar")]
    assert bot.edited == [{"message_id": 9, "text": "hecho", "buttons": None}]
    assert len(bot.answered) == 1


def test_callback_answer_explicito_no_se_duplica(r, tg_settings):
    r.callback("x:")(lambda ctx: ctx.answer("Listo"))
    bot = FakeOwnerBot()
    r.dispatch(callback_update("x:1"), bot=bot)
    assert [a["text"] for a in bot.answered] == ["Listo"]


def test_callback_sin_handler(r, tg_settings):
    bot = FakeOwnerBot()
    r.dispatch(callback_update("zzz"), bot=bot)
    assert [a["text"] for a in bot.answered] == ["Acción no disponible"]


def test_mensaje_de_voz(r, tg_settings):
    got = []
    r.message("voice")(lambda ctx: got.append(ctx.incoming.message["voice"]["file_id"]))
    r.dispatch(message_update(voice={"file_id": "abc", "duration": 3}), bot=FakeOwnerBot())
    assert got == ["abc"]


def test_texto_sin_handler_responde_ayuda(r, tg_settings):
    bot = FakeOwnerBot()
    r.dispatch(message_update("hola"), bot=bot)
    assert "/help" in bot.sent[-1]["text"]


def test_registro_duplicado_falla(r):
    r.command("a")(lambda ctx: None)
    with pytest.raises(ValueError):
        r.command("/A")(lambda ctx: None)
    r.callback("p:")(lambda ctx: None)
    with pytest.raises(ValueError):
        r.callback("p:")(lambda ctx: None)
    with pytest.raises(ValueError):
        r.message("sticker")


def test_router_global_tiene_los_basicos():
    from apps.bot.router import router

    assert {"start", "help"} <= set(router.commands)
