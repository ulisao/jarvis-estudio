from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from freezegun import freeze_time

from apps.bot import brief
from apps.bot.router import router
from apps.bot.tasks import daily_brief
from apps.bot.testing import FakeOwnerBot, callback_update
from core import costs
from core.contracts import registry
from core.contracts.fakes import FakeLeadRepository, FakeNotifier
from core.contracts.types import InteractionKind, LeadScore, LeadStatus, PlaceData, ServiceKind

# Lunes 28/09/2026 08:00 en Córdoba (UTC-3)
NOW = datetime(2026, 9, 28, 11, 0, tzinfo=timezone.utc)

pytestmark = pytest.mark.django_db


def add_lead(repo, nombre, score, *, place_id=None, motivo="No tiene web", servicio=ServiceKind.LANDING,
             status=LeadStatus.SUGERIDO, rubro="Ferretería", localidad="Rafaela", next_action_at=None):
    lead = repo.upsert_from_place(
        PlaceData(place_id=place_id or f"pid_{nombre}", nombre=nombre, rubro=rubro, localidad=localidad)
    )
    if score is not None:
        repo.save_score(lead.id, LeadScore(lead.id, score, motivo, servicio))
    repo.set_status(lead.id, status, next_action_at)
    return repo.get(lead.id)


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


def all_buttons(buttons):
    return [b for row in buttons for b in row]


# --- formato ---------------------------------------------------------------------


def test_brief_top5_ordenado_por_score_con_datos_y_maps(repo):
    for i, score in enumerate([40, 95, 70, 10, 88, 60]):
        add_lead(repo, f"Comercio{i}", score)
    add_lead(repo, "Ya contactado", 99, status=LeadStatus.CONTACTAR)
    text, buttons = brief.build_lead_brief(repo, NOW)

    assert text.startswith("☀️ *Brief de leads* — lunes 28/09")
    order = [text.index(f"Comercio{i}") for i in (1, 4, 2, 5, 0)]
    assert order == sorted(order)
    assert "Comercio3" not in text and "Ya contactado" not in text
    assert "*1.* Comercio1 · *95*/100" in text
    assert "Ferretería · Rafaela" in text
    assert "💡 No tiene web" in text and "🛠 Servicio: Landing" in text
    assert "📍 [Ver en Maps](https://www.google.com/maps/place/?q=place_id:pid_Comercio1)" in text
    assert len(buttons) == 5 and all(len(row) == 3 for row in buttons)
    first = repo.search("Comercio1")[0]
    assert [b.callback_data for b in buttons[0]] == [
        f"lead:{first.id}:contactar",
        f"lead:{first.id}:descartar",
        f"lead:{first.id}:mastarde",
    ]
    assert text.rstrip().endswith("💰 Gasto del mes: USD 0,00 de 10,00")


def test_brief_incluye_mas_tarde_vencidos(repo):
    add_lead(repo, "Vuelve", 50, status=LeadStatus.MAS_TARDE, next_action_at=NOW - timedelta(hours=1))
    add_lead(repo, "Todavia no", 90, status=LeadStatus.MAS_TARDE, next_action_at=NOW + timedelta(days=1))
    text, _ = brief.build_lead_brief(repo, NOW)
    assert "Vuelve" in text and "Todavia no" not in text


def test_escapa_markdown_y_campos_vacios(repo):
    lead = add_lead(repo, "Casa_Pepe *Top* [x]", None, rubro="", localidad="Sunchales")
    lead = repo.set_status(lead.id, LeadStatus.SUGERIDO)
    text, _ = brief.build_lead_brief(repo, NOW)
    assert r"Casa\_Pepe \*Top\* \[x]" in text
    assert "sin score" in text
    assert "\nSunchales\n" in text
    assert "Servicio" not in text and "💡" not in text


def test_lead_manual_sin_place_id_no_tiene_link(repo):
    lead = repo.create_manual("Manual", status=LeadStatus.SUGERIDO)
    text, _ = brief.build_lead_brief(repo, NOW)
    assert "Manual" in text and "Maps" not in text
    assert lead.maps_url == ""


@freeze_time(NOW)
def test_sin_leads_mensaje_corto_con_gasto(repo):
    costs.track("anthropic:haiku", "test", "1.235")
    text, buttons = brief.build_lead_brief(repo, NOW)
    assert buttons is None
    assert text == "☀️ *Brief de leads* — lunes 28/09\n\nSin leads nuevos hoy.\n\n💰 Gasto del mes: USD 1,24 de 10,00"


@freeze_time(NOW)
def test_gasto_del_mes_solo_cuenta_este_mes(repo, settings):
    settings.MONTHLY_BUDGET_USD = 10.0
    costs.track("anthropic:haiku", "este mes", "0.42")
    with freeze_time(datetime(2026, 8, 20, tzinfo=timezone.utc)):
        costs.track("anthropic:haiku", "mes pasado", "5")
    assert brief.budget_line(NOW) == "💰 Gasto del mes: USD 0,42 de 10,00"


def test_el_brief_se_reintenta_si_telegram_falla(monkeypatch):
    from apps.bot import tasks as bot_tasks
    from core.contracts import registry
    from core.contracts.fakes import FakeNotifier

    class UnaVezRoto(FakeNotifier):
        fallas = 0

        def send(self, text, buttons=None):
            if UnaVezRoto.fallas == 0:
                UnaVezRoto.fallas += 1
                raise RuntimeError("telegram caído")
            return super().send(text, buttons)

    monkeypatch.setattr(bot_tasks.unified, "build_unified_brief", lambda now: ("brief", None))
    notifier = UnaVezRoto()
    with registry.override("notifier", notifier):
        # Como el worker: sin propagar la excepción (los tests propagan por defecto y eso salta el reintento).
        result = bot_tasks.daily_brief.apply(throw=False)
    assert result.get() == notifier.sent[0].message_id and len(notifier.sent) == 1


@freeze_time(NOW)
def test_budget_line_muestra_el_tope_de_apify_y_el_corte(settings):
    from core import costs

    settings.APIFY_TOPE_MENSUAL_USD = 5
    costs.track("apify", "maps_search", "1.2")
    assert brief.budget_line(NOW) == "💰 Gasto del mes: USD 0,00 de 10,00 · Apify USD 1,20 de 5,00"
    costs.track("anthropic:sonnet", "x", "9.1")
    assert brief.budget_line(NOW).endswith("· ⚠️ pasó los USD 9,00: solo sigue Haiku")


def test_gasto_no_disponible_no_revienta(monkeypatch):
    def boom(now=None):
        raise RuntimeError("db caída")

    monkeypatch.setattr(costs, "month_total_general", boom)
    assert "no disponible" in brief.budget_line(NOW)


def test_callback_data_entra_en_64_bytes():
    data = brief.callback_data(10**18, "contactar")
    assert len(data.encode()) < 64
    assert brief.parse_callback(data) == (10**18, "contactar")
    assert brief.parse_callback("lead:x:contactar") is None
    assert brief.parse_callback("otro:1:contactar") is None


def test_format_usd():
    assert brief.format_usd(Decimal("0")) == "0,00"
    assert brief.format_usd(Decimal("9.995")) == "10,00"
    assert brief.format_usd(Decimal("1234.5")) == "1.234,50"


# --- tarea -----------------------------------------------------------------------


@freeze_time(NOW)
def test_daily_brief_manda_por_el_notifier(repo, notifier):
    add_lead(repo, "Ferretería El Tornillo", 92)
    message_id = daily_brief.delay().get()
    assert message_id == notifier.last.message_id
    assert "Ferretería El Tornillo" in notifier.last.text
    assert notifier.last.buttons[0][0].callback_data.endswith(":contactar")
    assert not notifier.last.urgent


@freeze_time(NOW)
def test_daily_brief_vacio(repo, notifier):
    daily_brief()
    assert "Sin leads nuevos hoy" in notifier.last.text
    assert notifier.last.buttons is None


@freeze_time(NOW)
def test_daily_brief_repo_roto_avisa_igual(notifier):
    class Broken(FakeLeadRepository):
        def pending_for_brief(self, n, now=None):
            raise RuntimeError("boom")

    with registry.override("lead_repository", Broken()):
        daily_brief()
    assert "No pude leer los leads" in notifier.last.text
    assert "Brief de leads y agenda" in notifier.last.text
    assert "Gasto del mes" in notifier.last.text


# --- botones ---------------------------------------------------------------------


def press(data, buttons, bot):
    router.dispatch(callback_update(data, message_id=55, buttons=buttons, date=int(NOW.timestamp())), bot=bot)


@pytest.mark.parametrize(
    "action,status,label",
    [
        ("contactar", LeadStatus.CONTACTAR, "✅ Para contactar"),
        ("descartar", LeadStatus.DESCARTADO, "❌ Descartado"),
        ("mastarde", LeadStatus.MAS_TARDE, "⏰ Más tarde (vuelve el 05/10)"),
    ],
)
@freeze_time(NOW)
def test_boton_cambia_estado_y_edita_el_brief(repo, tg_settings, action, status, label):
    a = add_lead(repo, "Primero", 90)
    b = add_lead(repo, "Segundo", 80)
    _, buttons = brief.build_lead_brief(repo, NOW)
    bot = FakeOwnerBot()

    press(f"lead:{a.id}:{action}", buttons, bot)

    lead = repo.get(a.id)
    assert lead.status == status
    if status == LeadStatus.MAS_TARDE:
        assert lead.next_action_at == NOW + timedelta(days=7)
    else:
        assert lead.next_action_at is None
    assert repo.get(b.id).status == LeadStatus.SUGERIDO
    assert bot.answered[-1]["text"] == f"Primero: {label}"
    assert not bot.sent  # nada de mensajes nuevos, y nada a terceros

    (edit,) = bot.edited
    assert edit["message_id"] == 55
    assert f"→ {label}" in edit["text"] and "Segundo" in edit["text"]
    assert edit["text"].startswith("☀️ *Brief de leads y agenda* — lunes 28/09")
    rows = edit["buttons"]
    assert [b.callback_data for b in rows[0]] == [f"lead:{a.id}:ok"]
    assert rows[0][0].text == f"1. {label}"
    assert len(rows[1]) == 3  # el segundo sigue pendiente

    (inter,) = repo.interactions(a.id)
    assert inter.kind == InteractionKind.ESTADO
    assert inter.extra["status"] == status.value and inter.extra["origen"] == "brief"


@freeze_time(NOW)
def test_dos_botones_seguidos_conservan_lo_resuelto(repo, tg_settings):
    a = add_lead(repo, "Primero", 90)
    b = add_lead(repo, "Segundo", 80)
    _, buttons = brief.build_lead_brief(repo, NOW)
    bot = FakeOwnerBot()
    press(f"lead:{a.id}:contactar", buttons, bot)
    press(f"lead:{b.id}:descartar", bot.edited[-1]["buttons"], bot)

    text = bot.edited[-1]["text"]
    assert "→ ✅ Para contactar" in text and "→ ❌ Descartado" in text
    assert [[x.callback_data for x in row] for row in bot.edited[-1]["buttons"]] == [
        [f"lead:{a.id}:ok"],
        [f"lead:{b.id}:ok"],
    ]


@freeze_time(NOW)
def test_boton_ok_solo_muestra_estado(repo, tg_settings):
    a = add_lead(repo, "Primero", 90, status=LeadStatus.CONTACTAR)
    bot = FakeOwnerBot()
    press(f"lead:{a.id}:ok", None, bot)
    assert bot.answered[-1]["text"] == "✅ Para contactar"
    assert not bot.edited and repo.interactions(a.id) == []


@freeze_time(NOW)
def test_lead_inexistente_respuesta_amable(repo, tg_settings):
    bot = FakeOwnerBot()
    press("lead:999:contactar", None, bot)
    assert "ya no existe" in bot.answered[-1]["text"]
    assert not bot.edited and not bot.sent


@freeze_time(NOW)
def test_boton_invalido_o_accion_desconocida(repo, tg_settings):
    bot = FakeOwnerBot()
    press("lead:abc:contactar", None, bot)
    a = add_lead(repo, "Primero", 90)
    press(f"lead:{a.id}:borrar", None, bot)
    assert [x["text"] for x in bot.answered] == ["Botón inválido", "Acción no disponible"]
    assert repo.get(a.id).status == LeadStatus.SUGERIDO


@freeze_time(NOW)
def test_boton_fuera_de_un_brief_cambia_estado_sin_editar(repo, tg_settings):
    a = add_lead(repo, "Primero", 90)
    bot = FakeOwnerBot()
    press(f"lead:{a.id}:contactar", None, bot)
    assert repo.get(a.id).status == LeadStatus.CONTACTAR
    assert not bot.edited


@freeze_time(NOW)
def test_lead_borrado_entre_medio_se_muestra_como_inexistente(repo, tg_settings):
    a = add_lead(repo, "Primero", 90)
    b = add_lead(repo, "Segundo", 80)
    _, buttons = brief.build_lead_brief(repo, NOW)
    del repo.leads[b.id]
    bot = FakeOwnerBot()
    press(f"lead:{a.id}:contactar", buttons, bot)
    assert f"(el lead #{b.id} ya no existe)" in bot.edited[-1]["text"]
    assert bot.edited[-1]["buttons"][1][0].callback_data == f"lead:{b.id}:ok"


@freeze_time(NOW)
def test_otro_chat_no_cambia_nada(repo, tg_settings):
    a = add_lead(repo, "Primero", 90)
    bot = FakeOwnerBot()
    router.dispatch(callback_update(f"lead:{a.id}:descartar", chat_id=1), bot=bot)
    assert repo.get(a.id).status == LeadStatus.SUGERIDO
    assert not bot.answered and not bot.edited


# --- pista de /ig (5.T1) ---------------------------------------------------------


def test_hint_ig_una_sola_vez_si_hay_leads_sin_instagram(repo, fabrica_on):
    for i in range(3):
        add_lead(repo, f"Comercio{i}", 50 + i)
    text, _ = brief.build_lead_brief(repo, NOW)
    assert text.count("/ig <id> @usuario") == 1
    assert "Tip: /ig <id> @usuario para que la landing tome su estética" in text


def test_sin_hint_si_todos_tienen_instagram(repo):
    lead = add_lead(repo, "Comercio", 50)
    repo.set_instagram(lead.id, "comercio")
    text, _ = brief.build_lead_brief(repo, NOW)
    assert "/ig" not in text


def test_sin_hint_si_no_hay_leads(repo):
    text, _ = brief.build_lead_brief(repo, NOW)
    assert "/ig" not in text
