from datetime import datetime, timedelta, timezone
from unittest import mock

import pytest
from freezegun import freeze_time

from apps.bot.handlers import commands_leads, commands_prospect
from apps.bot.router import router
from apps.bot.testing import FakeOwnerBot, callback_update, command_update
from apps.bot.text import clip, join_blocks
from core import costs
from core.contracts import registry
from core.contracts.fakes import FakeLeadRepository, FakeNotifier
from core.contracts.types import InteractionKind, LeadScore, LeadStatus, PlaceData, ServiceKind

# Lunes 28/09/2026 08:00 en Córdoba (UTC-3)
NOW = datetime(2026, 9, 28, 11, 0, tzinfo=timezone.utc)

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("tg_settings")]


def add_lead(repo, nombre, score=80, *, status=LeadStatus.SUGERIDO, next_action_at=None, telefono="",
             localidad="Rafaela", web="", web_check=None):
    lead = repo.upsert_from_place(
        PlaceData(place_id=f"pid_{nombre}", nombre=nombre, rubro="Ferretería", localidad=localidad,
                  telefono=telefono, web=web)
    )
    if score is not None:
        repo.save_score(lead.id, LeadScore(lead.id, score, "No tiene web", ServiceKind.LANDING))
    repo.set_status(lead.id, status, next_action_at)
    if web_check is not None:
        repo.leads[lead.id].web_check = web_check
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


@pytest.fixture
def bot():
    return FakeOwnerBot()


def cmd(text, bot, chat_id=None):
    return router.dispatch(command_update(text, chat_id=chat_id), bot=bot)


def press(data, bot, chat_id=None):
    return router.dispatch(callback_update(data, chat_id=chat_id, message_id=55), bot=bot)


def last(bot):
    return bot.sent[-1]["text"]


# --- /help ----------------------------------------------------------------------


def test_help_lista_los_comandos_nuevos(bot):
    cmd("/help", bot)
    text = last(bot)
    for name in ("pendientes", "lead", "nota", "gasto", "buscar"):
        assert f"/{name} — " in text


# --- /pendientes ----------------------------------------------------------------


@freeze_time(NOW)
def test_pendientes_ordena_por_fecha_con_telefono_y_maps(repo, bot):
    add_lead(repo, "Sin fecha", 99, status=LeadStatus.CONTACTAR, telefono="03492 123456")
    add_lead(repo, "Tarde", 50, status=LeadStatus.CONTACTAR, next_action_at=NOW + timedelta(days=3))
    add_lead(repo, "Temprano", 40, status=LeadStatus.CONTACTAR, next_action_at=NOW + timedelta(hours=2))
    add_lead(repo, "Sugerido", 90)

    cmd("/pendientes", bot)
    text = last(bot)
    assert text.startswith("📋 *Para contactar* (3):")
    order = [text.index(x) for x in ("Temprano", "Tarde", "Sin fecha")]
    assert order == sorted(order)
    assert "Sugerido" not in text
    assert "📅 28/09 10:00" in text  # hora de Córdoba
    assert "📅 sin fecha (marcado el 28/09)" in text
    assert "📞 03492 123456" in text and "📞 sin teléfono" in text
    assert "[Ver en Maps](https://www.google.com/maps/place/?q=place_id:pid_Temprano)" in text


def test_pendientes_vacio_mensaje_amable(repo, bot):
    add_lead(repo, "Sugerido", 90)
    cmd("/pendientes", bot)
    assert "No tenés leads para contactar" in last(bot)


def test_pendientes_largo_entra_en_4096(repo, bot):
    for i in range(200):
        add_lead(repo, f"Comercio con nombre bastante largo número {i}", status=LeadStatus.CONTACTAR,
                 telefono="+54 9 3492 55-5555")
    cmd("/pendientes", bot)
    text = last(bot)
    assert len(text) <= 4096
    assert "… y " in text and text.endswith("más")


def test_chat_ajeno_ignorado(repo, bot):
    add_lead(repo, "Ferretería", status=LeadStatus.CONTACTAR)
    for text in ("/pendientes", "/lead Ferr", "/nota 1 hola", "/gasto", "/buscar ahora"):
        assert cmd(text, bot, chat_id=1) is False
    assert press("ficha:1", bot, chat_id=1) is False
    assert press("prospect:confirm", bot, chat_id=1) is False
    assert not bot.sent and not bot.answered and not bot.edited
    assert repo.interactions(1) == []


# --- /lead ----------------------------------------------------------------------


@freeze_time(NOW)
def test_lead_un_resultado_muestra_ficha_e_historial(repo, bot):
    lead = add_lead(repo, "Ferretería El Tornillo", 92, telefono="03492 123456", web="http://tornillo.com",
                    web_check={"exists": True, "status": 200, "https": False, "whatsapp_link": False})
    for i in range(7):
        repo.add_interaction(lead.id, InteractionKind.NOTA, f"nota {i}")
    add_lead(repo, "Otra cosa")

    cmd("/lead tornillo", bot)
    msg = bot.sent[-1]
    text = msg["text"]
    assert text.startswith(f"🏪 *Ferretería El Tornillo* · *92*/100 · #{lead.id}")
    assert "Estado: 💡 Sugerido" in text
    assert "💡 No tiene web" in text and "🛠 Servicio: Landing" in text
    assert "📞 03492 123456" in text
    assert "🌐 http://tornillo.com — responde OK, HTTPS ✗, WhatsApp ✗" in text
    assert "Ver en Maps" in text
    assert "*Historial* (últimas 5 de 7):" in text
    assert "nota 1" not in text and "nota 2" in text and "nota 6" in text
    assert "📝 28/09 08:00 — nota 6" in text
    assert [b.callback_data for b in msg["buttons"][0]] == [
        f"ficha:{lead.id}:contactar", f"ficha:{lead.id}:descartar", f"ficha:{lead.id}:mastarde",
    ]


def test_lead_sin_web_y_sin_historial(repo, bot):
    lead = add_lead(repo, "Kiosco", web_check={"exists": False})
    cmd("/lead kiosco", bot)
    text = last(bot)
    assert "🌐 no tiene web" in text
    assert f"Sin historial todavía. Agregá una nota con /nota {lead.id} <texto>" in text


def test_lead_por_id(repo, bot):
    lead = add_lead(repo, "Kiosco")
    cmd(f"/lead {lead.id}", bot)
    assert "*Kiosco*" in last(bot)


def test_lead_varios_resultados_botones_ficha(repo, bot):
    ids = [add_lead(repo, f"Panadería {i}", score=10 * i).id for i in range(1, 11)]
    cmd("/lead panader", bot)
    msg = bot.sent[-1]
    assert "Encontré 10 leads" in msg["text"] and "muestro los 8" in msg["text"]
    datas = [row[0].callback_data for row in msg["buttons"]]
    assert datas == [f"ficha:{i}" for i in reversed(ids)][:8]  # score desc
    assert msg["buttons"][0][0].text == "Panadería 10 (Rafaela) · 100"

    press(datas[0], bot)
    assert "*Panadería 10*" in last(bot)
    assert bot.answered[-1]["text"] is None


def test_lead_ninguno_y_sin_args(repo, bot):
    cmd("/lead", bot)
    assert last(bot).startswith("Uso: /lead")
    cmd("/lead zzz_nada", bot)
    assert "No encontré leads con «zzz\\_nada»" in last(bot)


def test_ficha_largo_entra_en_4096(repo, bot):
    lead = add_lead(repo, "Largo")
    for i in range(5):
        repo.add_interaction(lead.id, InteractionKind.NOTA, "x" * 2000)
    cmd("/lead largo", bot)
    assert len(last(bot)) <= 4096


@freeze_time(NOW)
def test_ficha_boton_cambia_estado_y_reedita(repo, bot):
    lead = add_lead(repo, "Kiosco")
    press(f"ficha:{lead.id}:mastarde", bot)
    updated = repo.get(lead.id)
    assert updated.status == LeadStatus.MAS_TARDE
    assert updated.next_action_at == NOW + timedelta(days=7)
    assert bot.answered[-1]["text"].startswith("Kiosco: ⏰ Más tarde")
    (edit,) = bot.edited
    assert edit["message_id"] == 55 and "Estado: ⏰ Más tarde (📅 05/10 08:00)" in edit["text"]
    assert "🔄" in edit["text"] and "Ficha: mas\\_tarde" in edit["text"]
    (inter,) = repo.interactions(lead.id)
    assert inter.kind == InteractionKind.ESTADO and inter.extra["origen"] == "ficha"


def test_ficha_botones_invalidos(repo, bot):
    lead = add_lead(repo, "Kiosco")
    press("ficha:abc", bot)
    press("ficha:999", bot)
    press(f"ficha:{lead.id}:borrar", bot)
    press("ficha:999:contactar", bot)
    assert [a["text"] for a in bot.answered] == [
        "Botón inválido", "Ese lead ya no existe", "Acción no disponible", "Ese lead ya no existe",
    ]
    assert repo.get(lead.id).status == LeadStatus.SUGERIDO and not bot.edited


def test_boton_lead_del_brief_sigue_andando(repo, bot):
    lead = add_lead(repo, "Kiosco")
    press(f"lead:{lead.id}:contactar", bot)
    assert repo.get(lead.id).status == LeadStatus.CONTACTAR
    assert repo.interactions(lead.id)[0].text == "Brief: contactar"


# --- /nota ----------------------------------------------------------------------


def test_nota_crea_interaction(repo, bot):
    lead = add_lead(repo, "Kiosco")
    cmd(f"/nota {lead.id} Llamar después de las 17, pregunta por Marta", bot)
    (inter,) = repo.interactions(lead.id)
    assert inter.kind == InteractionKind.NOTA
    assert inter.text == "Llamar después de las 17, pregunta por Marta"
    assert inter.extra == {"origen": "telegram"}
    assert last(bot) == f"📝 Nota guardada en Kiosco (#{lead.id})."


def test_nota_acepta_numeral(repo, bot):
    lead = add_lead(repo, "Kiosco")
    cmd(f"/nota #{lead.id} hola", bot)
    assert repo.interactions(lead.id)[0].text == "hola"


@pytest.mark.parametrize(
    "text,expected",
    [
        ("/nota", "Uso: /nota"),
        ("/nota 1", "Uso: /nota"),
        ("/nota abc hola", "no es un id válido"),
        ("/nota 0 hola", "número positivo"),
        ("/nota 999 hola", "No existe el lead #999"),
    ],
)
def test_nota_casos_borde(repo, bot, text, expected):
    add_lead(repo, "Kiosco")
    cmd(text, bot)
    assert expected in last(bot)
    assert repo.interactions(1) == []


# --- /gasto ---------------------------------------------------------------------


@freeze_time(NOW)
def test_gasto_desglose_por_proveedor(repo, bot):
    costs.track("anthropic:haiku", "score", "0.40")
    costs.track("anthropic:sonnet", "fabrica", "1.10")
    costs.track("google_places", "search", 0, requests=1)
    costs.track("google_places", "search", 0, requests=1)
    costs.track("vapi", "llamada", "0.25")
    with freeze_time(datetime(2026, 8, 20, tzinfo=timezone.utc)):
        costs.track("vapi", "mes pasado", "5")

    cmd("/gasto", bot)
    text = last(bot)
    assert text.startswith("💰 *Gasto de septiembre 2026*")
    assert "🤖 Anthropic (IA): USD 1,50" in text
    assert "   · haiku: USD 0,40" in text and "   · sonnet: USD 1,10" in text
    assert "📍 Google Places: USD 0,00" in text and "2 requests, quedan 898 este mes" in text
    assert "📞 Vapi (histórico): USD 0,25" in text
    assert "*Total sin Apify: USD 1,75 de 10,00* (17%)" in text
    assert "✅ Todo prendido. Quedan USD 7,25 hasta el corte de USD 9,00." in text


@freeze_time(NOW)
def test_gasto_pasado_el_corte(repo, bot):
    costs.track("anthropic:haiku", "mucho", "9.2")
    cmd("/gasto", bot)
    text = last(bot)
    assert "Pasaste el corte de USD 9,00: apagados Sonnet y Places" in text
    assert "Solo sigue Haiku hasta USD 10,00" in text


@freeze_time(NOW)
def test_gasto_muestra_el_tope_propio_de_apify(repo, bot, settings):
    settings.APIFY_TOPE_MENSUAL_USD = 5
    costs.track("apify", "maps_search", "1.66")
    cmd("/gasto", bot)
    assert "   · tope propio USD 5,00 (quedan USD 3,34)" in last(bot)


@freeze_time(NOW)
def test_gasto_presupuesto_agotado(repo, bot):
    costs.track("anthropic:haiku", "todo", "10")
    cmd("/gasto", bot)
    assert "está todo apagado" in last(bot)


def test_gasto_db_rota_no_revienta(repo, bot, monkeypatch):
    monkeypatch.setattr(costs, "month_by_provider", mock.Mock(side_effect=RuntimeError("db")))
    cmd("/gasto", bot)
    assert "No pude calcular el gasto" in last(bot)


# --- /buscar ahora --------------------------------------------------------------


@freeze_time(NOW)
def test_buscar_ahora_con_apify_dice_la_fuente_y_el_costo(repo, bot, settings):
    from apps.leads.maps_apify import estimate_usd
    from apps.leads.models import SearchTarget

    settings.LEADS_SOURCE = "apify"
    settings.APIFY_MAPS_MAX_PER_SEARCH = 5
    settings.PROSPECCION_LUGARES_SEMANALES = 70
    activos = SearchTarget.objects.filter(activo=True).count()
    cmd("/buscar ahora", bot)
    text = last(bot)
    assert "Google Maps (Apify)" in text and "Google Places" not in text
    esperado = commands_prospect.format_usd(commands_prospect.Decimal(str(estimate_usd(14, 5))))
    assert f"Cuesta hasta USD {esperado}" in text and "tope de Apify" in text
    assert f"14 búsquedas × 5 lugares, rotan entre {activos} activas" in text
    assert "todos los rubros" not in text


@pytest.mark.parametrize("activos, tope, lugares", [(66, 5, 70), (3, 5, 70), (66, 5, 3), (66, 7, 70), (66, 5, 0)])
def test_buscar_ahora_cuenta_las_busquedas_como_la_prospeccion(activos, tope, lugares):
    from apps.leads.tasks import cantidad_de_busquedas

    assert commands_prospect.busquedas_por_corrida(activos, tope, lugares) == cantidad_de_busquedas(
        activos, tope, lugares
    )


@freeze_time(NOW)
def test_buscar_ahora_con_apify_sin_tope_avisa(repo, bot, settings):
    settings.LEADS_SOURCE = "apify"
    settings.APIFY_TOPE_MENSUAL_USD = 1
    costs.track("apify", "maps_search", "0.99")
    cmd("/buscar ahora", bot)
    assert "Apify está apagado por presupuesto" in last(bot)


@freeze_time(NOW)
def test_buscar_ahora_pide_confirmacion(repo, bot, settings):
    settings.LEADS_SOURCE = "places"
    costs.track("google_places", "search", 0, requests=1)
    with mock.patch.object(commands_prospect.current_app, "send_task") as send_task:
        cmd("/buscar ahora", bot)
    send_task.assert_not_called()
    msg = bot.sent[-1]
    assert "¿Corro la prospección ahora?" in msg["text"]
    assert "Quedan 899 requests de Places este mes." in msg["text"]
    assert [b.callback_data for b in msg["buttons"][0]] == ["prospect:confirm", "prospect:cancel"]
    assert [b.text for b in msg["buttons"][0]] == ["✅ Sí, buscar", "✖️ Cancelar"]


@freeze_time(NOW)
def test_buscar_avisa_si_places_apagado(repo, bot, settings):
    settings.LEADS_SOURCE = "places"
    costs.track("anthropic:haiku", "mucho", "9.5")
    cmd("/buscar ahora", bot)
    assert "Places está apagado por presupuesto" in last(bot)


def test_buscar_sin_ahora_muestra_uso(repo, bot):
    cmd("/buscar", bot)
    assert last(bot).startswith("Uso: /buscar ahora")
    assert bot.sent[-1]["buttons"] is None


def test_confirmar_dispara_la_tarea_por_nombre(repo, bot):
    with mock.patch.object(commands_prospect.current_app, "send_task") as send_task:
        send_task.return_value = mock.Mock(id="abc-123")
        press("prospect:confirm", bot)
    send_task.assert_called_once_with("apps.leads.tasks.prospect_weekly")
    assert bot.answered[-1]["text"] == "Búsqueda en marcha"
    assert "Prospección en marcha" in bot.edited[-1]["text"] and "abc-123" in bot.edited[-1]["text"]
    assert bot.edited[-1]["buttons"] is None  # saca los botones: no se dispara dos veces


def test_cancelar_no_dispara(repo, bot):
    with mock.patch.object(commands_prospect.current_app, "send_task") as send_task:
        press("prospect:cancel", bot)
        press("prospect:otra", bot)
    send_task.assert_not_called()
    assert bot.edited[-1]["text"] == "Prospección cancelada."
    assert [a["text"] for a in bot.answered] == ["Cancelado", "Acción no disponible"]


def test_confirmar_con_broker_caido(repo, bot):
    with mock.patch.object(commands_prospect.current_app, "send_task", side_effect=OSError("redis")):
        press("prospect:confirm", bot)
    assert "No pude encolar" in bot.edited[-1]["text"]


def test_no_importa_apps_leads():
    import inspect

    for module in (commands_leads, commands_prospect):
        source = inspect.getsource(module)
        assert "from apps.leads" not in source and "import apps.leads" not in source


# --- utilidades -----------------------------------------------------------------


def test_clip_y_join_blocks():
    assert clip("abc", 3) == "abc" and clip("abcd", 3) == "ab…"
    out = join_blocks("H", ["x" * 10] * 10, limit=50)
    assert len(out) <= 50 and out.endswith("más")
    assert join_blocks("H", ["a", "b"]) == "H\n\na\n\nb"


def test_notifier_no_se_usa_en_comandos(repo, bot, notifier):
    add_lead(repo, "Kiosco", status=LeadStatus.CONTACTAR)
    cmd("/pendientes", bot)
    assert notifier.sent == []  # responden por el bot del contexto, no por el Notifier


def test_web_check_summary_muestra_los_anuncios_pagos():
    from core.contracts.types import Lead

    lead = Lead(id=1, nombre="X", web="x.com", web_check={
        "exists": True, "status": 200, "https": True, "viewport": True, "whatsapp_link": False,
        "anuncios": ["meta", "google_ads"],
    })
    assert commands_leads.web_check_summary(lead).endswith("paga anuncios: Meta, Google Ads")
    lead.web_check = {**lead.web_check, "anuncios": []}
    assert "anuncios" not in commands_leads.web_check_summary(lead)


def test_boton_construir_demo_encola_la_tarea_y_saca_el_boton():
    from apps.bot.handlers import demos as demos_handler

    bot = FakeOwnerBot()
    with mock.patch.object(demos_handler.current_app, "send_task") as send_task:
        press("demo:12:construir", bot)
    send_task.assert_called_once_with("apps.leads.tasks.construir_demo", args=[12])
    assert "Armando" in bot.answered[-1]["text"] and bot.edited[-1]["buttons"] is None


def test_boton_construir_demo_invalido():
    from apps.bot.handlers import demos as demos_handler

    bot = FakeOwnerBot()
    with mock.patch.object(demos_handler.current_app, "send_task") as send_task:
        press("demo:x:construir", bot)
    send_task.assert_not_called()
