"""/ig con la Fábrica apagada (leads-ig): sin usuario busca solo; con @usuario lo carga a mano.

El trabajo lo hace `apps.leads.tasks.enriquecer_instagram`, que el bot encola por nombre con
`send_task` (no importa `apps.leads`) y que le manda el resultado a Ulises.
"""

from datetime import datetime, timezone
from decimal import Decimal
from unittest import mock

import pytest

from apps.bot import ig_text
from apps.bot.handlers import commands_ig, commands_prospect
from apps.bot.router import router
from apps.bot.testing import FakeOwnerBot, callback_update, command_update
from core.contracts import registry
from core.contracts.fakes import FakeInstagramSource, FakeLeadRepository
from core.contracts.types import PlaceData

NOW = datetime(2026, 10, 29, 15, 0, tzinfo=timezone.utc)
TAREA = "apps.leads.tasks.enriquecer_instagram"

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("tg_settings")]


@pytest.fixture(autouse=True)
def limpio(settings):
    from django.core.cache import cache

    settings.FABRICA_ACTIVA = False
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def repo():
    r = FakeLeadRepository(now=NOW)
    with registry.override("lead_repository", r):
        yield r


@pytest.fixture
def source():
    s = FakeInstagramSource()
    with registry.override("instagram_source", s):
        yield s


@pytest.fixture
def send_task():
    with mock.patch.object(commands_ig.current_app, "send_task") as m:
        m.return_value = mock.Mock(id="t-1")
        yield m


@pytest.fixture
def bot():
    return FakeOwnerBot()


def add_lead(repo, nombre, localidad="Rafaela"):
    return repo.upsert_from_place(PlaceData(place_id=f"pid_{nombre}", nombre=nombre, rubro="Ferretería", localidad=localidad))


def cmd(text, bot):
    return router.dispatch(command_update(text), bot=bot)


def press(data, bot):
    return router.dispatch(callback_update(data, message_id=55), bot=bot)


# --- parseo ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "args, esperado",
    [
        ("", None),
        ("@ferre.lopez", None),  # falta el lead
        ("12", ("12", None)),
        ("Ferretería López", ("Ferretería López", None)),
        ("12 @Ferre.Lopez", ("12", "@Ferre.Lopez")),
        ("Ferretería López https://www.instagram.com/ferre/", ("Ferretería López", "https://www.instagram.com/ferre/")),
    ],
)
def test_parse_args(args, esperado):
    assert ig_text.parse_args(args) == esperado


def test_sin_argumentos_muestra_el_uso(repo, bot, send_task):
    cmd("/ig", bot)
    assert bot.sent[-1]["text"].startswith("Uso: /ig <lead> [@usuario]")
    send_task.assert_not_called()


def test_existe_y_sale_en_help_con_la_fabrica_apagada(repo, bot):
    cmd("/help", bot)
    assert "/ig — " in bot.sent[-1]["text"]


# --- sin usuario: búsqueda automática ----------------------------------------------------------


def test_por_id_busca_solo_y_encola_por_nombre(repo, bot, send_task, source):
    lead = add_lead(repo, "Ferretería López")
    cmd(f"/ig {lead.id}", bot)
    send_task.assert_called_once_with(TAREA, args=[lead.id], kwargs={"forzar": True, "avisar": True})
    assert "Busco el Instagram de Ferretería López" in bot.sent[-1]["text"]
    assert source.calls == []  # el bot no lee Instagram: lo hace la tarea de leads


def test_por_texto_unico(repo, bot, send_task):
    lead = add_lead(repo, "Ferretería López")
    cmd("/ig Ferretería López", bot)
    send_task.assert_called_once_with(TAREA, args=[lead.id], kwargs={"forzar": True, "avisar": True})


def test_varios_leads_botones_y_elegir(repo, bot, send_task):
    a = add_lead(repo, "Ferretería López")
    b = add_lead(repo, "Ferretería Sur", "Sunchales")
    cmd("/ig Ferretería", bot)
    datos = [x.callback_data for fila in bot.sent[-1]["buttons"] for x in fila]
    assert datos == [f"ig:auto:{a.id}", f"ig:auto:{b.id}", "ig:no"]
    send_task.assert_not_called()  # nada se gasta sin elegir
    press(f"ig:auto:{b.id}", bot)
    send_task.assert_called_once_with(TAREA, args=[b.id], kwargs={"forzar": True, "avisar": True})
    assert bot.edited[-1]["text"].startswith("🔎 Busco el Instagram de Ferretería Sur")
    assert bot.edited[-1]["buttons"] is None


def test_doble_toque_no_encola_dos_veces(repo, bot, send_task):
    lead = add_lead(repo, "Ferretería López")
    cmd(f"/ig {lead.id}", bot)
    cmd(f"/ig {lead.id}", bot)
    assert send_task.call_count == 1
    assert "Ya lo estoy buscando" in bot.sent[-1]["text"]


def test_lead_inexistente(repo, bot, send_task):
    cmd("/ig 999", bot)
    assert "No existe el lead #999" in bot.sent[-1]["text"]
    send_task.assert_not_called()


def test_si_no_se_puede_encolar_avisa_y_suelta_el_lock(repo, bot, send_task):
    lead = add_lead(repo, "Ferretería López")
    send_task.side_effect = OSError("redis")
    cmd(f"/ig {lead.id}", bot)
    assert "No pude encolar" in bot.sent[-1]["text"]
    send_task.side_effect = None
    cmd(f"/ig {lead.id}", bot)
    assert send_task.call_count == 2


# --- con @usuario: carga manual ----------------------------------------------------------------


def test_con_usuario_lo_carga_a_mano_y_baja_su_perfil(repo, bot, send_task, source):
    lead = add_lead(repo, "Ferretería López")
    cmd(f"/ig {lead.id} https://www.instagram.com/Ferre.Lopez/?hl=es", bot)
    send_task.assert_called_once_with(
        TAREA, args=[lead.id], kwargs={"usuario": "ferre.lopez", "forzar": True, "avisar": True}
    )
    assert "@ferre.lopez" in bot.sent[-1]["text"].replace("\\", "")
    assert source.calls == []


def test_usuario_invalido_no_encola(repo, bot, send_task):
    lead = add_lead(repo, "Ferretería López")
    cmd(f"/ig {lead.id} @a-b", bot)
    assert "no parece un usuario de Instagram" in bot.sent[-1]["text"]
    send_task.assert_not_called()


def test_boton_viejo_de_la_fabrica_no_rompe(repo, bot, send_task):
    press("ig:ok:1:ferre", bot)
    assert bot.answered[-1]["text"] == "Botón inválido"
    send_task.assert_not_called()


# --- /buscar ahora avisa el costo del Instagram automático --------------------------------------


def test_buscar_ahora_suma_el_instagram(repo, bot, settings):
    settings.LEADS_SOURCE = "apify"
    settings.PROSPECCION_LUGARES_SEMANALES = 70
    settings.APIFY_MAPS_MAX_PER_SEARCH = 5
    settings.IG_AUTO_ACTIVO = True
    settings.IG_CANDIDATOS_MAX = 1
    cmd("/buscar ahora", bot)
    assert "Instagram de esos leads: hasta USD 0,60 más" in bot.sent[-1]["text"]
    settings.IG_AUTO_ACTIVO = False
    cmd("/buscar ahora", bot)
    assert "Instagram" not in bot.sent[-1]["text"]


def test_precios_del_instagram_iguales_que_en_leads():
    from apps.leads import google_apify, instagram

    assert commands_prospect.IG_GOOGLE_USD == Decimal(str(google_apify.ESTIMATE_USD))
    assert commands_prospect.IG_PERFIL_USD == Decimal(str(instagram.ESTIMATE_USD))
