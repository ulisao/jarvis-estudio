"""9.T1: con FABRICA_ACTIVA=False /armar no existe; con True anda como siempre.

/ig ya no es de la Fábrica (leads-ig): existe siempre; lo que depende de la Fábrica es el análisis de
estética de `/ig <lead> @usuario` (ver `test_commands_ig_auto.py`)."""

import pytest

from apps.bot import brief
from apps.bot.handlers import commands_leads
from apps.bot.router import Router, router
from apps.bot.testing import FakeOwnerBot, callback_update, command_update
from core.contracts import registry
from core.contracts.fakes import FakeLeadRepository
from core.contracts.types import PlaceData, ServiceKind

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("tg_settings")]


def run(update):
    bot = FakeOwnerBot()
    router.dispatch(update, bot=bot)
    return bot


@pytest.fixture
def lead():
    repo = FakeLeadRepository()
    with registry.override("lead_repository", repo):
        created = repo.upsert_from_place(PlaceData(place_id="p1", nombre="Ferre", rubro="Ferretería", localidad="Rafaela"))
        repo.leads[created.id].servicio_sugerido = ServiceKind.LANDING
        yield repo.get(created.id)


def test_apagada_las_tareas_encoladas_no_arman_nada(settings):
    # Una tarea encolada antes de apagarla (o disparada por nombre) no gasta Sonnet ni Apify.
    from apps.bot.tasks import analyze_instagram, build_and_report
    from core.contracts.fakes import FakeInstagramSource, FakeNotifier, FakeServiceBuilder

    settings.FABRICA_ACTIVA = False
    notifier, builder, source = FakeNotifier(), FakeServiceBuilder(), FakeInstagramSource()
    with (
        registry.override("notifier", notifier),
        registry.override("service_builder", builder),
        registry.override("instagram_source", source),
    ):
        build_and_report("landing", 1)
        analyze_instagram(1, "ferre")
    assert builder.built == [] and source.calls == []
    assert len(notifier.sent) == 2 and all("Fábrica está apagada" in m.text for m in notifier.sent)


@pytest.mark.parametrize("text", ["/armar landing 1"])
def test_apagada_comandos_son_desconocidos(settings, text):
    settings.FABRICA_ACTIVA = False
    bot = run(command_update(text))
    assert bot.sent[-1]["text"].startswith("No conozco /")


@pytest.mark.parametrize("data", ["armar:ok:landing:1", "armar:no"])
def test_apagada_callbacks_viejos_responden_sin_romper(settings, data):
    settings.FABRICA_ACTIVA = False
    bot = run(callback_update(data))
    assert [a["text"] for a in bot.answered] == ["La Fábrica está apagada"]
    assert not bot.edited and not bot.sent


@pytest.mark.parametrize("name", ["/armar"])
def test_apagada_no_aparecen_en_help(settings, name):
    settings.FABRICA_ACTIVA = False
    help_text = run(command_update("/help")).sent[-1]["text"]
    assert name + " " not in help_text and "/help" in help_text


def test_encendida_help_y_comandos(settings):
    settings.FABRICA_ACTIVA = True
    help_text = run(command_update("/help")).sent[-1]["text"]
    assert "/armar — " in help_text and "/ig — " in help_text
    assert run(command_update("/armar")).sent[-1]["text"].startswith("Uso: /armar")


def test_ficha_boton_armar_segun_flag(settings, lead):
    def labels():
        _, buttons = commands_leads.render_ficha(lead, [])
        return [b.text for row in buttons for b in row]

    settings.FABRICA_ACTIVA = False
    assert not any("Armar" in t for t in labels())
    settings.FABRICA_ACTIVA = True
    assert any("Armar" in t for t in labels())


def test_hint_de_ig_en_el_brief_segun_flag(settings, lead):
    settings.FABRICA_ACTIVA = False
    text, _ = brief.lead_section([(lead.id, lead)], set())
    assert "/ig" not in text
    settings.FABRICA_ACTIVA = True
    text, _ = brief.lead_section([(lead.id, lead)], set())
    assert "/ig" in text


def test_start_dice_ulisao():
    text = run(command_update("/start")).sent[-1]["text"]
    assert "Ulisao" in text and "Jarvis" not in text


def test_router_enabled_se_evalua_al_despachar(settings):
    r = Router()
    r.command("x", "X", enabled=lambda: settings.FABRICA_ACTIVA)(lambda ctx: ctx.reply("ok"))
    settings.FABRICA_ACTIVA = False
    bot = FakeOwnerBot()
    r.dispatch(command_update("/x"), bot=bot)
    assert bot.sent[-1]["text"].startswith("No conozco")
    settings.FABRICA_ACTIVA = True
    r.dispatch(command_update("/x"), bot=bot)
    assert bot.sent[-1]["text"] == "ok"
