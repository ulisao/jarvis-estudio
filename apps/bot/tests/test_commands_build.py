"""/armar (3.T1): confirmación de costo, build en Celery (eager) y resultado para Ulises."""

import dataclasses
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from apps.bot import build_text
from apps.bot.handlers import commands_leads
from apps.bot.router import router
from apps.bot.tasks import build_and_report
from apps.bot.testing import FakeOwnerBot, callback_update, command_update
from core import costs
from core.contracts import registry
from core.contracts.fakes import FakeLeadRepository, FakeNotifier, FakeServiceBuilder
from core.contracts.ports import BudgetExceeded
from core.contracts.types import LeadScore, PlaceData, ServiceKind

NOW = datetime(2026, 9, 28, 15, 0, tzinfo=timezone.utc)

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("tg_settings", "fabrica_on")]


def add_lead(repo, nombre, localidad="Rafaela", servicio=ServiceKind.LANDING):
    lead = repo.upsert_from_place(PlaceData(place_id=f"pid_{nombre}", nombre=nombre, rubro="Ferretería", localidad=localidad))
    repo.save_score(lead.id, LeadScore(lead.id, 80, "No tiene web", servicio))
    return repo.get(lead.id)


@pytest.fixture(autouse=True)
def clear_cache():
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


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
def builder(repo):
    b = FakeServiceBuilder(repo=repo)
    with registry.override("service_builder", b):
        yield b


@pytest.fixture
def bot():
    return FakeOwnerBot()


def cmd(text, bot):
    return router.dispatch(command_update(text), bot=bot)


def press(data, bot, message_id=55):
    return router.dispatch(callback_update(data, message_id=message_id), bot=bot)


def datas(buttons):
    return [b.callback_data for row in buttons or [] for b in row]


# --- flujo completo ----------------------------------------------------------------


def test_flujo_completo_landing(repo, notifier, builder, bot):
    lead = add_lead(repo, "Ferretería López")
    costs.track("anthropic:haiku", "score_leads", "0.42")

    cmd(f"/armar landing {lead.id}", bot)
    msg = bot.sent[-1]
    assert "Armar *Landing* para *Ferretería López*" in msg["text"]
    assert "costo estimado USD 0,05 (hasta el doble si reintenta)" in msg["text"]
    assert "gasto del mes USD 0,42 de 10,00" in msg["text"]
    assert "modelo económico" not in msg["text"]
    assert datas(msg["buttons"]) == [f"armar:ok:landing:{lead.id}", "armar:no"]
    assert [b.text for b in msg["buttons"][0]] == ["✅ Sí, armar", "✖️ Cancelar"]
    assert builder.built == []  # nada se arma sin confirmar

    press(f"armar:ok:landing:{lead.id}", bot)
    assert bot.edited[-1]["text"].startswith("⏳ Armando *Landing*")
    assert bot.edited[-1]["buttons"] is None  # sin botones: no se dispara dos veces
    assert len(builder.built) == 1
    assert builder.built[0].kind == ServiceKind.LANDING and builder.built[0].lead_id == lead.id

    result = notifier.last.text
    assert f"https://fake-preview.invalid/landing/{lead.id}" in result
    assert "\\[COMPLETAR]" in result and "• nombre" in result
    assert "Revisalo antes de mandarlo" in result
    assert "No se mandó nada al cliente" in result
    assert "económico" not in result
    assert notifier.last.buttons is None


def test_id_con_numeral_y_alias_bot(repo, notifier, builder, bot):
    lead = add_lead(repo, "Panadería Sol")
    cmd(f"/armar bot #{lead.id}", bot)
    assert "*Bot de WhatsApp*" in bot.sent[-1]["text"]
    assert "USD 0,04" in bot.sent[-1]["text"]
    assert datas(bot.sent[-1]["buttons"])[0] == f"armar:ok:bot_whatsapp:{lead.id}"


def test_bot_y_recepcionista_avisan_el_json(repo, notifier, bot):
    lead = add_lead(repo, "Consultorio Paz")

    class JsonBuilder(FakeServiceBuilder):
        def build(self, kind, lead_id):
            d = super().build(kind, lead_id)
            return dataclasses.replace(d, preview_url="", build_path="/app/builds/1-x/dist/assistant.json")

    with registry.override("service_builder", JsonBuilder(repo=repo)):
        press(f"armar:ok:recepcionista:{lead.id}", bot)
    text = notifier.last.text
    assert "/app/builds/1-x/dist/assistant.json" in text
    assert "admin" in text
    assert "Sin preview" not in text


def test_cancelar(repo, notifier, builder, bot):
    lead = add_lead(repo, "Ferretería López")
    cmd(f"/armar landing {lead.id}", bot)
    press("armar:no", bot)
    assert "cancelado" in bot.edited[-1]["text"].lower()
    assert bot.edited[-1]["buttons"] is None
    assert builder.built == [] and notifier.sent == []


# --- elegir el lead ----------------------------------------------------------------


def test_lead_por_texto_con_un_resultado(repo, builder, bot):
    lead = add_lead(repo, "Ferretería López")
    cmd("/armar landing lópez", bot)
    assert datas(bot.sent[-1]["buttons"])[0] == f"armar:ok:landing:{lead.id}"


def test_lead_por_texto_con_varios_resultados(repo, notifier, builder, bot):
    a = add_lead(repo, "Ferretería Norte", localidad="Rafaela")
    b = add_lead(repo, "Ferretería Sur", localidad="Sunchales")
    cmd("/armar landing ferretería", bot)
    msg = bot.sent[-1]
    assert "Encontré 2 leads" in msg["text"]
    assert set(datas(msg["buttons"])) == {f"armar:pick:landing:{a.id}", f"armar:pick:landing:{b.id}", "armar:no"}
    assert builder.built == []

    press(f"armar:pick:landing:{b.id}", bot)
    edited = bot.edited[-1]
    assert "*Ferretería Sur*" in edited["text"]
    assert datas(edited["buttons"]) == [f"armar:ok:landing:{b.id}", "armar:no"]

    press(f"armar:ok:landing:{b.id}", bot)
    assert builder.built[0].lead_id == b.id
    assert "Ferretería Sur" in notifier.last.text


def test_lead_inexistente(repo, builder, bot):
    cmd("/armar landing 999", bot)
    assert "No existe el lead #999" in bot.sent[-1]["text"]
    cmd("/armar landing zzzz", bot)
    assert "No encontré leads" in bot.sent[-1]["text"]
    assert bot.sent[-1]["buttons"] is None


def test_kind_invalido_y_uso(repo, builder, bot):
    add_lead(repo, "Ferretería López")
    cmd("/armar tienda 1", bot)
    assert "No sé armar «tienda»" in bot.sent[-1]["text"]
    cmd("/armar ninguno 1", bot)
    assert "No sé armar" in bot.sent[-1]["text"]
    cmd("/armar", bot)
    assert bot.sent[-1]["text"].startswith("Uso: /armar")
    cmd("/armar landing", bot)
    assert bot.sent[-1]["text"].startswith("Uso: /armar")
    assert builder.built == []


def test_callbacks_invalidos(repo, builder, bot):
    press("armar:ok:ninguno:1", bot)
    press("armar:ok:landing:abc", bot)
    press("armar:ok:landing:77", bot)  # lead inexistente
    assert [a["text"] for a in bot.answered] == ["Botón inválido", "Botón inválido", "Ese lead ya no existe"]
    assert builder.built == []


# --- presupuesto -------------------------------------------------------------------


def test_sonnet_cortado_avisa_modelo_economico(repo, builder, bot):
    lead = add_lead(repo, "Ferretería López")
    costs.track("anthropic:sonnet", "fabrica", "8.97")  # 8,97 + 0,05 >= 9: Sonnet cortado
    cmd(f"/armar landing {lead.id}", bot)
    text = bot.sent[-1]["text"]
    assert "modelo económico (Haiku)" in text
    assert "gasto del mes USD 8,97 de 10,00" in text
    assert datas(bot.sent[-1]["buttons"])[0] == f"armar:ok:landing:{lead.id}"


def test_sin_presupuesto_no_ofrece_armar(repo, builder, bot):
    lead = add_lead(repo, "Ferretería López")
    costs.track("anthropic:haiku", "varios", "9.97")
    cmd(f"/armar landing {lead.id}", bot)
    assert "No hay presupuesto" in bot.sent[-1]["text"]
    assert bot.sent[-1]["buttons"] is None


def test_resultado_con_modelo_economico(repo, notifier, bot):
    lead = add_lead(repo, "Ferretería López")

    class EcoBuilder(FakeServiceBuilder):
        def build(self, kind, lead_id):
            return dataclasses.replace(super().build(kind, lead_id), modelo_economico=True)

    with registry.override("service_builder", EcoBuilder(repo=repo)):
        press(f"armar:ok:landing:{lead.id}", bot)
    assert "Generado con modelo económico" in notifier.last.text


# --- errores del builder -----------------------------------------------------------


def test_builder_con_error_muestra_sin_preview(repo, notifier, bot):
    lead = add_lead(repo, "Ferretería López")

    class ErrBuilder(FakeServiceBuilder):
        def build(self, kind, lead_id):
            d = super().build(kind, lead_id)
            return dataclasses.replace(d, preview_url="", error="Cloudflare: faltan credenciales")

    with registry.override("service_builder", ErrBuilder(repo=repo)):
        press(f"armar:ok:landing:{lead.id}", bot)
    text = notifier.last.text
    assert "Sin preview: Cloudflare: faltan credenciales" in text
    assert "fake-preview" not in text
    assert "Revisalo antes de mandarlo" in text


@pytest.mark.parametrize(
    "exc, expected",
    [
        (BudgetExceeded("sin plata"), "no queda presupuesto"),
        (ValueError("no se puede armar"), "no se puede armar"),
        (RuntimeError("boom"), "error inesperado"),
    ],
)
def test_errores_del_build_no_revientan(repo, notifier, bot, exc, expected):
    lead = add_lead(repo, "Ferretería López")

    class Boom(FakeServiceBuilder):
        def build(self, kind, lead_id):
            raise exc

    with registry.override("service_builder", Boom(repo=repo)):
        press(f"armar:ok:landing:{lead.id}", bot)
    assert expected in notifier.last.text
    assert "Ferretería López" in notifier.last.text


def test_lead_borrado_entre_confirmar_y_armar(repo, notifier, builder):
    lead = add_lead(repo, "Ferretería López")
    del repo.leads[lead.id]
    assert build_and_report("landing", lead.id, 55) == notifier.last.message_id
    assert "el lead ya no existe" in notifier.last.text


def test_task_con_kind_invalido(repo, notifier, builder):
    build_and_report("tienda", 1)
    assert "No pude armar" in notifier.last.text
    assert builder.built == []


def test_notifier_caido_no_revienta(repo, builder):
    class Down(FakeNotifier):
        def send(self, *a, **k):
            raise RuntimeError("telegram caído")

    lead = add_lead(repo, "Ferretería López")
    with registry.override("notifier", Down()):
        assert build_and_report("landing", lead.id) is None


def test_doble_tap_del_ok_arma_una_sola_vez(repo, notifier, builder, bot):
    lead = add_lead(repo, "Ferretería López")
    press(f"armar:ok:landing:{lead.id}", bot, message_id=90)
    press(f"armar:ok:landing:{lead.id}", bot, message_id=90)
    assert len(builder.built) == 1
    assert len(notifier.sent) == 1
    assert bot.answered[-1]["text"] == "Ya lo estoy armando"


def test_campos_largos_se_recortan_a_4096(repo, notifier, bot):
    lead = add_lead(repo, "Ferretería López")

    class Many(FakeServiceBuilder):
        def build(self, kind, lead_id):
            d = super().build(kind, lead_id)
            return dataclasses.replace(d, campos_completar=[f"servicios[{i}].descripcion_larga_del_item" for i in range(400)])

    with registry.override("service_builder", Many(repo=repo)):
        press(f"armar:ok:landing:{lead.id}", bot)
    text = notifier.last.text
    assert len(text) <= 4096
    assert "más" in text
    assert text.endswith("Revisalo antes de mandarlo.")


# --- botón en la ficha -------------------------------------------------------------


def test_ficha_tiene_boton_armar_servicio_sugerido(repo, builder, bot):
    lead = add_lead(repo, "Ferretería López", servicio=ServiceKind.BOT_WHATSAPP)
    cmd(f"/lead {lead.id}", bot)
    buttons = bot.sent[-1]["buttons"]
    assert buttons[1][0].text == "🛠 Armar bot de whatsapp"
    assert buttons[1][0].callback_data == f"armar:ask:bot_whatsapp:{lead.id}"

    press(f"armar:ask:bot_whatsapp:{lead.id}", bot)
    msg = bot.sent[-1]  # mensaje nuevo: la ficha no se pisa
    assert "Armar *Bot de WhatsApp* para *Ferretería López*" in msg["text"]
    assert datas(msg["buttons"]) == [f"armar:ok:bot_whatsapp:{lead.id}", "armar:no"]
    assert bot.edited == []


def test_ficha_sin_servicio_no_tiene_boton(repo, bot):
    lead = add_lead(repo, "Ferretería López", servicio=ServiceKind.NINGUNO)
    text, buttons = commands_leads.render_ficha(repo.get(lead.id), [])
    assert len(buttons) == 1


def test_help_lista_armar(bot):
    cmd("/help", bot)
    assert "/armar — " in bot.sent[-1]["text"]


def test_callback_data_entra_en_64_bytes():
    assert len(build_text.cb("pick", ServiceKind.BOT_WHATSAPP, 10**12).encode()) <= 64
    assert build_text.parse_cb("armar:ok:landing:12") == ("ok", ServiceKind.LANDING, 12)
    assert build_text.parse_kind("BOT") == ServiceKind.BOT_WHATSAPP
    assert Decimal("0.05") == FakeServiceBuilder().estimate_usd("landing")
