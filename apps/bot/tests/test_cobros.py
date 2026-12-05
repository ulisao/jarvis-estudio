"""T6/S5: /horas, /cobros y los cobros en /hoy y en el brief diario."""

from datetime import date, datetime, timezone as tz
from decimal import Decimal

import pytest
from freezegun import freeze_time

from apps.bot.router import router
from apps.bot.testing import FakeOwnerBot, command_update
from apps.estudio.models import Cobro, Proyecto, RegistroHoras

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("tg_settings")]


@pytest.fixture
def bot():
    return FakeOwnerBot()


def cmd(bot, texto):
    router.dispatch(command_update(texto), bot=bot)
    return bot.sent[-1]["text"]


@pytest.fixture
def proyecto():
    return Proyecto.objects.create(nombre="Web_Sol")


def cobro(proyecto, venc, monto="1000", desc="Anticipo 50%"):
    return Cobro.objects.create(proyecto=proyecto, descripcion=desc, monto=Decimal(monto), vencimiento=date.fromisoformat(venc))


@freeze_time("2026-11-10 12:00")
def test_horas_registra_con_nota_y_fecha_de_hoy(bot, proyecto):
    texto = cmd(bot, f"/horas {proyecto.pk} 2,5 armé el home")
    r = RegistroHoras.objects.get()
    assert (r.proyecto, r.horas, r.nota, r.fecha) == (proyecto, Decimal("2.5"), "armé el home", date(2026, 11, 10))
    assert "2.5" in texto and "Web\\_Sol" in texto and "total 2.5" in texto


def test_horas_sin_nota_y_acumula_total(bot, proyecto):
    cmd(bot, f"/horas {proyecto.pk} 1")
    texto = cmd(bot, f"/horas {proyecto.pk} 2")
    assert RegistroHoras.objects.count() == 2 and "3" in texto


@pytest.mark.parametrize("args", ["", "x", "1", "abc 2", "{id} 0", "{id} -1", "{id} abc", "{id} 25", "999999 2", "{id} 1e3", "{id} nan"])
def test_horas_con_entrada_mala_no_guarda_nada(bot, proyecto, args):
    texto = cmd(bot, "/horas " + args.replace("{id}", str(proyecto.pk)))
    assert RegistroHoras.objects.count() == 0
    assert "Uso: /horas" in texto or "No encontré" in texto


def test_cobros_lista_vencidos_y_pendientes_sin_cobrados(bot, proyecto, settings):
    settings.PANEL_BASE_URL = "https://panel.example.com"
    with freeze_time("2026-11-10 12:00"):
        cobro(proyecto, "2026-11-01", "500", "Vencido uno")
        cobro(proyecto, "2026-11-14", "700", "Futuro")
        cobro(proyecto, "2026-11-02", "9", "Ya pagado").marcar_cobrado()
        texto = cmd(bot, "/cobros")
    assert "Vencido uno" in texto and "vencido" in texto and "Futuro" in texto and "Ya pagado" not in texto
    assert "500" in texto and "ARS" in texto and "Web\\_Sol" in texto


def test_cobros_vacio(bot):
    assert "Sin cobros pendientes" in cmd(bot, "/cobros")


def test_horas_y_cobros_figuran_en_help(bot):
    ayuda = cmd(bot, "/help")
    assert "/horas" in ayuda and "/cobros" in ayuda


@freeze_time("2026-11-10 15:00")
def test_hoy_incluye_cobros(bot, proyecto):
    cobro(proyecto, "2026-11-08")
    texto = cmd(bot, "/hoy")
    assert "Cobrar" in texto and "Anticipo 50%" in texto and "vencido" in texto


@freeze_time("2026-11-10 15:00")
def test_brief_marca_una_linea_por_cobro_vencido_y_calla_si_no_hay(bot, proyecto):
    from apps.bot.unified import build_unified_brief

    ahora = datetime(2026, 11, 10, 15, 0, tzinfo=tz.utc)
    cobro(proyecto, "2026-11-20", desc="Futuro")  # no vencido: no va al brief
    sin, _ = build_unified_brief(ahora)
    assert "Cobros vencidos" not in sin
    cobro(proyecto, "2026-11-01", desc="Vieja A")
    cobro(proyecto, "2026-11-05", desc="Vieja B")
    con, _ = build_unified_brief(ahora)
    assert "Cobros vencidos" in con and "Vieja A" in con and "Vieja B" in con and "Futuro" not in con
