import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from unittest import mock

import pytest
from celery import current_app
from freezegun import freeze_time

from apps.bot import tasks, voice_alerts
from apps.bot.notifier import TelegramNotifier
from apps.bot.router import router
from apps.bot.testing import FakeOwnerBot
from core.contracts import registry
from core.contracts.fakes import FakeLeadRepository, FakeNotifier
from core.contracts.types import Call, InteractionKind

FIXTURES = Path(__file__).parent / "fixtures"
# Lunes 28/09/2026 18:30 en Córdoba (UTC-3)
NOW = datetime(2026, 9, 28, 21, 30, tzinfo=timezone.utc)

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("tg_settings")]


def load(name):
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture
def repo():
    r = FakeLeadRepository(now=NOW)
    with registry.override("lead_repository", r):
        yield r


@pytest.fixture
def notifier():
    n = FakeNotifier()
    with registry.override("notifier", n):
        yield n


@pytest.fixture
def bot():
    return FakeOwnerBot()


# --- Formato del aviso urgente ----------------------------------------------------


def test_format_urgent():
    assert voice_alerts.format_urgent("Ana", "Panadería", "+54 9 3492 555555") == (
        "🔴 Quiere hablar ahora: Ana (Panadería)\n📞 +54 9 3492 555555"
    )
    assert voice_alerts.format_urgent("Ana") == "🔴 Quiere hablar ahora: Ana"
    assert voice_alerts.format_urgent("", "Panadería") == "🔴 Quiere hablar ahora: Alguien (Panadería)"


def test_format_urgent_escapa_el_markdown():
    # Se manda con parse_mode Markdown: lo que dijo el cliente no puede meter links ni formato.
    assert voice_alerts.format_urgent("*Ana*", "[x](https://evil.example)", "+54_9") == (
        "🔴 Quiere hablar ahora: \\*Ana\\* (\\[x](https://evil.example))\n📞 +54\\_9"
    )


def test_reminder_text_escapa_quien_salvo_en_texto_plano():
    assert voice_alerts.reminder_text("549", "*Ana*") == "⏰ Recordatorio: llamar a +549 (\\*Ana\\*)"
    assert voice_alerts.reminder_text("549", "*Ana*", markdown=False) == "⏰ Recordatorio: llamar a +549 (*Ana*)"


@freeze_time(NOW)
def test_lo_llamo_despues_edita_en_texto_plano_y_el_recordatorio_escapa(repo, notifier, bot):
    # `message.text` llega sin los escapes: reenviarlo con Markdown convertiría "[x](url)" en un link.
    update = load("callback_llamar_despues.json")
    message = update["callback_query"]["message"]
    message["text"] = message["text"].replace("Ana", "[Ana](https://evil.example)")
    router.dispatch(update, bot=bot)
    (edited,) = bot.edited
    assert edited["plain"] is True and "[Ana](https://evil.example)" in edited["text"]
    (msg,) = notifier.sent  # eager: el recordatorio sale en el acto, con Markdown y escapado
    assert "(\\[Ana](https://evil.example) (Panadería La Espiga))" in msg.text


def test_edit_en_texto_plano_no_manda_parse_mode(tg_api):
    from apps.bot.telegram_api import OwnerBot

    OwnerBot().edit_message_text(5, "[x](https://evil.example)", plain=True)
    assert "parse_mode" not in json.loads(tg_api.calls[-1].request.content)
    OwnerBot().edit_message_text(5, "hola")
    assert json.loads(tg_api.calls[-1].request.content)["parse_mode"] == "Markdown"


@pytest.mark.parametrize(
    "text, expected",
    [
        # ya formateado con format_urgent: no se duplica nada
        ("🔴 Quiere hablar ahora: Ana (Panadería)\n📞 +54 9 3492 555555",
         "🔴 Quiere hablar ahora: Ana (Panadería)\n📞 +54 9 3492 555555"),
        # con 🔴 pero sin teléfono: se agrega la línea 📞 desde call_link
        ("🔴 Quiere hablar ahora: Ana (Panadería)",
         "🔴 Quiere hablar ahora: Ana (Panadería)\n📞 +5493492555555"),
        # sin prefijo: se agrega
        ("Ana (Panadería)", "🔴 Quiere hablar ahora: Ana (Panadería)\n📞 +5493492555555"),
    ],
)
def test_normalize_urgent(text, expected):
    assert voice_alerts.normalize_urgent(text, "tel:+5493492555555") == expected


def test_send_urgent_real_aplica_formato_sin_duplicar(tg_api):
    text = voice_alerts.format_urgent("Ana", "Panadería La Espiga", "+5493492555555")
    msg = TelegramNotifier().send_urgent(text, call_link="tel:+5493492555555")
    payload = json.loads(tg_api.calls[-1].request.content)
    assert payload["text"] == text
    assert payload["text"].count("🔴") == 1 and payload["text"].count("📞") == 1
    assert payload["disable_notification"] is False
    rows = payload["reply_markup"]["inline_keyboard"]
    assert [b["text"] for b in rows[0]] == ["📞 Llamar", "💬 WhatsApp"]
    assert rows[1] == [{"text": "⏰ Lo llamo después", "callback_data": "llamar_despues:5493492555555"}]
    assert msg.text == text


def test_send_urgent_real_agrega_prefijo_si_falta(tg_api):
    TelegramNotifier().send_urgent("Ana (Panadería)", call_link="tel:+5493492555555")
    payload = json.loads(tg_api.calls[-1].request.content)
    assert payload["text"] == "🔴 Quiere hablar ahora: Ana (Panadería)\n📞 +5493492555555"


# --- "Lo llamo después" -----------------------------------------------------------


@freeze_time(NOW)
def test_lo_llamo_despues_programa_recordatorio_a_2_horas(repo, notifier, bot):
    lead = repo.create_manual("Panadería La Espiga", "03492 555555")
    update = load("callback_llamar_despues.json")
    with mock.patch.object(tasks.remind_callback, "apply_async") as apply_async:
        assert router.dispatch(update, bot=bot)

    apply_async.assert_called_once_with(
        args=["5493492555555"], kwargs={"who": "Ana (Panadería La Espiga)"}, countdown=7200
    )
    assert bot.answered == [{"callback_query_id": "4122387562138471235", "text": "Te lo recuerdo en 2 horas"}]

    (edited,) = bot.edited
    assert edited["message_id"] == 321
    assert edited["text"].startswith("🔴 Quiere hablar ahora: Ana (Panadería La Espiga)")
    assert "te lo recuerdo a las 20:30" in edited["text"]  # 18:30 Córdoba + 2 h
    # quedan Llamar / WhatsApp, se va "Lo llamo después"
    assert [[b.text for b in row] for row in edited["buttons"]] == [["📞 Llamar", "💬 WhatsApp"]]

    (interaction,) = repo.interactions(lead.id)
    assert interaction.kind == InteractionKind.CALLBACK
    assert interaction.extra["telefono"] == "+5493492555555"
    assert interaction.extra["remind_at"] == "2026-09-28T23:30:00+00:00"
    assert not notifier.sent  # el recordatorio sale recién a las 2 horas


@freeze_time(NOW)
def test_lo_llamo_despues_sin_lead_programa_igual(repo, notifier, bot):
    update = load("callback_llamar_despues.json")
    with mock.patch.object(tasks.remind_callback, "apply_async") as apply_async:
        router.dispatch(update, bot=bot)
    assert apply_async.call_args.kwargs["countdown"] == 7200
    assert bot.answered[-1]["text"] == "Te lo recuerdo en 2 horas"
    assert all(not repo.interactions(i) for i in repo.leads)


@freeze_time(NOW)
def test_lo_llamo_despues_eager_manda_recordatorio(repo, notifier, bot):
    """Con Celery eager (settings de test) el recordatorio se ejecuta en el acto."""
    assert current_app.conf.task_always_eager
    router.dispatch(load("callback_llamar_despues.json"), bot=bot)
    (msg,) = notifier.sent
    assert msg.text == "⏰ Recordatorio: llamar a +5493492555555 (Ana (Panadería La Espiga))"
    assert msg.buttons[0][0].url == "tel:+5493492555555"
    assert msg.buttons[0][1].url == "https://wa.me/5493492555555"


@freeze_time(NOW)
def test_lo_llamo_despues_marca_el_call_pendiente_por_nombre(repo, notifier, bot):
    """2.V5: se encola `apps.voice.tasks.mark_callback_pending` por nombre (sin importar voz)."""
    with mock.patch.object(current_app, "send_task") as send_task:
        router.dispatch(load("callback_llamar_despues.json"), bot=bot)
    send_task.assert_called_once_with("apps.voice.tasks.mark_callback_pending", args=["5493492555555"])
    assert bot.answered[-1]["text"] == "Te lo recuerdo en 2 horas"


@freeze_time(NOW)
def test_lo_llamo_despues_si_falla_marcar_el_call_programa_igual(repo, notifier, bot):
    with mock.patch.object(current_app, "send_task", side_effect=RuntimeError("broker caído")):
        with mock.patch.object(tasks.remind_callback, "apply_async") as apply_async:
            router.dispatch(load("callback_llamar_despues.json"), bot=bot)
    apply_async.assert_called_once()
    assert bot.answered[-1]["text"] == "Te lo recuerdo en 2 horas"


def test_lo_llamo_despues_boton_invalido(repo, bot):
    update = load("callback_llamar_despues.json")
    update["callback_query"]["data"] = "llamar_despues:"
    with mock.patch.object(tasks.remind_callback, "apply_async") as apply_async:
        router.dispatch(update, bot=bot)
    apply_async.assert_not_called()
    assert bot.answered[-1]["text"] == "Botón inválido"
    assert not bot.edited


def test_lo_llamo_despues_de_otro_chat_se_ignora(repo, bot):
    update = load("callback_llamar_despues.json")
    update["callback_query"]["message"]["chat"]["id"] = 999
    with mock.patch.object(tasks.remind_callback, "apply_async") as apply_async:
        assert router.dispatch(update, bot=bot) is False
    apply_async.assert_not_called()
    assert not bot.answered


def test_remind_callback_sin_quien(notifier):
    tasks.remind_callback("5493492555555")
    assert notifier.last.text == "⏰ Recordatorio: llamar a +5493492555555"


# --- Resumen de llamada terminada ---------------------------------------------------


def test_call_dict_ida_y_vuelta():
    call = voice_alerts.call_from_dict(load("call_ended.json"))
    assert call == Call(
        id=17,
        vapi_call_id="vapi-call-8f2c1d",
        duracion_seg=205,
        costo_usd=Decimal("0.4213"),
        resultado="quiere_hablar",
        resumen=call.resumen,
        lead_id=5,
        transcript_url="https://storage.vapi.ai/transcripts/8f2c1d.txt",
        nombre="Ana",
        telefono="+54 9 3492 55-5555",
        callback_pendiente=True,
        created_at=datetime(2026, 9, 28, 21, 14, 5, tzinfo=timezone.utc),
    )
    assert voice_alerts.call_from_dict(voice_alerts.call_to_dict(call)) == call
    json.dumps(voice_alerts.call_to_dict(call))  # serializable


def test_call_from_dict_tolerante():
    call = voice_alerts.call_from_dict({"vapi_call_id": "x", "extra": 1, "created_at": "2026-09-28T10:00:00"})
    assert call.id == 0 and call.costo_usd == Decimal("0") and call.lead_id is None
    assert call.created_at.tzinfo is not None


def test_notify_call_summary_con_lead(repo, notifier, settings):
    settings.PUBLIC_BASE_URL = "https://jarvis.example.com"
    for _ in range(5):
        repo.create_manual("Panadería La Espiga")
    msg = voice_alerts.notify_call_summary(voice_alerts.call_from_dict(load("call_ended.json")))
    assert notifier.sent == [msg] and not msg.urgent
    text = msg.text
    assert "Llamada terminada" in text and "Ana (Panadería La Espiga)" in text
    assert "3 min 25 s" in text
    assert "USD 0.42" in text
    assert "quiere\\_hablar" in text  # escapado para Markdown
    assert "quiere una web con pedidos" in text
    assert "Pidió que lo llamen" in text
    assert "https://jarvis.example.com/admin/leads/lead/5/change/" in text
    assert "LAN" in text  # el admin no sale por el túnel
    assert "https://storage.vapi.ai/transcripts/8f2c1d.txt" in text


def test_notify_call_summary_sin_lead(repo, notifier):
    data = load("call_ended.json") | {"lead_id": None, "resumen": "", "callback_pendiente": False,
                                      "duracion_seg": 42, "transcript_url": ""}
    msg = voice_alerts.notify_call_summary(voice_alerts.call_from_dict(data))
    assert "42 s" in msg.text and "Sin resumen" in msg.text and "Sin lead asociado" in msg.text
    assert "/admin/" not in msg.text and "Pidió" not in msg.text


def test_tarea_notify_call_summary_por_nombre(repo, notifier):
    """2.V3 la dispara por nombre con un dict (sin importar apps.bot)."""
    task = current_app.tasks["apps.bot.tasks.notify_call_summary"]
    message_id = task.delay(load("call_ended.json")).get()
    assert message_id == notifier.last.message_id
    assert "Llamada terminada" in notifier.last.text


def test_tarea_notify_call_summary_no_revienta_si_falla_el_envio(repo):
    class Broken(FakeNotifier):
        def send(self, *a, **k):
            raise RuntimeError("telegram caído")

    with registry.override("notifier", Broken()):
        assert tasks.notify_call_summary(load("call_ended.json")) is None
