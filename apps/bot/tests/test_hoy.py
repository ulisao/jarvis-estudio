"""T5/S4: /hoy y su sección en el brief diario."""

from datetime import date, datetime, timezone as tz

import pytest
from freezegun import freeze_time

from apps.bot.router import router
from apps.bot.testing import FakeOwnerBot, command_update
from apps.consultas.models import Consulta
from apps.estudio.models import PiezaContenido, Tarea
from apps.leads.models import Lead

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("tg_settings")]


@pytest.fixture
def bot():
    return FakeOwnerBot()


def cmd(bot, texto):
    router.dispatch(command_update(texto), bot=bot)
    return bot.sent[-1]["text"]


@freeze_time("2026-11-10 15:00")
def test_hoy_resume_las_secciones_con_links_al_panel(bot, settings):
    settings.PANEL_BASE_URL = "https://panel.example.com"
    p = PiezaContenido.objects.create(idea="Carrusel_precios", estado="programado", fecha=date(2026, 11, 10))
    lead = Lead.objects.create(nombre="Panadería *Sol*", status="contactar")
    c = Consulta.objects.create(nombre="Ana", contacto="x", estado="nueva")
    Consulta.objects.filter(pk=c.pk).update(recibida=datetime(2026, 11, 9, 10, 0, tzinfo=tz.utc))
    Tarea.objects.create(titulo="Mandar factura", fecha=date(2026, 11, 9))
    texto = cmd(bot, "/hoy")
    assert "Publicar" in texto and "responder" in texto and "Tareas" in texto and "Cobrar" in texto
    assert "Carrusel\\_precios" in texto and "Panadería \\*Sol\\*" in texto  # Markdown escapado
    assert f"https://panel.example.com/panel/contenido/{p.pk}/" in texto
    assert f"https://panel.example.com/panel/leads/{lead.pk}/" in texto
    assert f"https://panel.example.com/panel/consultas/{c.pk}/" in texto
    assert "vencida" in texto and "Mandar factura" in texto


@freeze_time("2026-11-10 15:00")
def test_hoy_vacio_dice_que_no_hay_nada(bot):
    texto = cmd(bot, "/hoy")
    assert "Nada para publicar" in texto and "Nadie esperando" in texto


def test_hoy_figura_en_help(bot):
    assert "/hoy" in cmd(bot, "/help")


@freeze_time("2026-11-10 15:00")
def test_brief_unificado_incluye_publicar_solo_si_hay(bot):
    from apps.bot.unified import build_unified_brief
    ahora = datetime(2026, 11, 10, 15, 0, tzinfo=tz.utc)
    sin, _ = build_unified_brief(ahora)
    assert "Publicar hoy" not in sin
    PiezaContenido.objects.create(idea="Reel", estado="programado", fecha=date(2026, 11, 10))
    con, _ = build_unified_brief(ahora)
    assert "Publicar hoy" in con and "Reel" in con
