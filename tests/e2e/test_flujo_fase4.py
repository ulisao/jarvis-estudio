"""4.Q — Integración Fase 4: el asistente personal de punta a punta.

Implementaciones **reales** en el registry (`NotionPersonalContext` para contexto y escritura,
`DjangoLeadRepository`, `DjangoCallLog`, `AnthropicLLMClient`, `TelegramNotifier`) y todo el
HTTP externo mockeado con respx (`assert_all_mocked=True`): Notion (con el `NotionSim` con
estado de 4.P3), Google Calendar (`GET /events`), Messages API de Anthropic y Bot API de
Telegram. Nada sale a la red.

Decisión del Despachante (voz local apagada): donde el doc dice "audio", acá es un mensaje de
texto ("recordame el TP del jueves"); un audio o nota de voz recibe "la voz está desactivada"
sin ninguna llamada al LLM, a la transcripción ni a Notion.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import anthropic  # noqa: F401  (importarlo antes de congelar el reloj: pydantic.v1 revienta con FakeDate)
import httpx
import pytest
from freezegun import freeze_time

from apps.leads.models import Interaction as InteractionModel
from apps.leads.models import Lead as LeadModel
from apps.personal import calendar as gcal
from apps.personal.models import NotionSource
from apps.personal.tests.google_sim import configure as configure_google
from apps.personal.tests.google_sim import save_credential
from apps.personal.tests.notion_sim import API as NOTION_API
from apps.personal.tests.notion_sim import DB_ACA, DB_COM, DB_IDEAS, DB_TRA, NotionSim
from apps.personal.tests.notion_sim import load as notion_load
from conftest import (
    OWNER,
    REAL_PORTS,
    VOICE_PORTS,
    AnthropicMessages,
    as_incoming,
    last_sent,
    owner_callback,
    owner_command,
    post_webhook,
)
from core import costs
from core.contracts import registry
from core.contracts.types import Call, InteractionKind, LeadScore, LeadStatus, PlaceData, ServiceKind
from core.costs.models import ApiCost

pytestmark = pytest.mark.django_db

ROOT = Path(__file__).resolve().parents[2]
GCAL_EVENTS = f"{gcal.API}/calendars/primary/events"
INTRUDER = "999000111"

# Jueves 01/10/2026 08:00 en Córdoba (UTC-3): las fixtures de 4.P1/4.P5 están armadas para ese día.
THURSDAY_8AM = datetime(2026, 10, 1, 11, 0, tzinfo=timezone.utc)
# Lunes 28/09/2026 07:30 Córdoba: "el jueves" es el 01/10.
MONDAY_730 = datetime(2026, 9, 28, 10, 30, tzinfo=timezone.utc)

SUMMARY = "Hoy tenés parcial y dentista.\nEl jueves entregás el TP.\nAna espera tu llamada."

LLAMADA = {  # 11:00 Córdoba
    "id": "ev1", "status": "confirmed", "summary": "Llamada con cliente",
    "start": {"dateTime": "2026-10-01T11:00:00-03:00"}, "end": {"dateTime": "2026-10-01T11:30:00-03:00"},
}
CANCELADO = {
    "id": "ev3", "status": "cancelled", "summary": "Reunión cancelada",
    "start": {"dateTime": "2026-10-01T09:00:00-03:00"},
}


# --- Helpers ---------------------------------------------------------------------------


def haiku(text: str, tokens_in: int = 450, tokens_out: int = 90) -> dict[str, Any]:
    """Respuesta de la Messages API (formato real) con `usage` de Haiku."""
    return {
        "id": "msg_e2e_haiku", "type": "message", "role": "assistant", "model": "claude-haiku-4-5",
        "content": [{"type": "text", "text": text}], "stop_reason": "end_turn", "stop_sequence": None,
        "usage": {"input_tokens": tokens_in, "output_tokens": tokens_out},
    }


def intent(intencion: str, **fields: Any) -> dict[str, Any]:
    body = {"intencion": intencion, "titulo": None, "fecha": None, "lead": None, "texto": None, **fields}
    return haiku(json.dumps(body, ensure_ascii=False), tokens_in=380, tokens_out=60)


def say(client, text: str, *, chat_id: str | int = OWNER):
    return post_webhook(client, owner_command(text, chat_id=chat_id))


def voice_update(kind: str = "voice", *, chat_id: str | int = OWNER) -> dict[str, Any]:
    update = owner_command("", chat_id=chat_id)
    message = update["message"]
    message.pop("text")
    message[kind] = {"file_id": "AwACAgEAAxkBAAI", "duration": 6, "mime_type": "audio/ogg", "file_size": 20480}
    return update


def hosts_called(http_mock) -> set[str]:
    return {call.request.url.host for call in http_mock.calls}


def notion_calls(http_mock) -> list[tuple[str, str]]:
    return [(c.request.method, c.request.url.path) for c in http_mock.calls if c.request.url.host == "api.notion.com"]


def notion_writes(http_mock) -> list[dict[str, Any]]:
    return [json.loads(c.request.content) for c in http_mock.calls
            if c.request.url.host == "api.notion.com" and c.request.method == "POST" and c.request.url.path == "/v1/pages"]


def no_calls(http_mock) -> bool:
    return len(http_mock.calls) == 0


def texts(telegram) -> list[str]:
    return [m["text"] for m in telegram.of("sendMessage")]


def make_lead(name: str, score: int = 0, status: LeadStatus = LeadStatus.SUGERIDO, localidad: str = "Marcos Juárez") -> int:
    repo = registry.get_lead_repository()
    lead = repo.upsert_from_place(
        PlaceData(place_id=f"p-{name}", nombre=name, rubro="Comercio", localidad=f"{localidad}, Córdoba")
    )
    if score:
        repo.save_score(lead.id, LeadScore(lead.id, score, f"Motivo de {name}", ServiceKind.LANDING))
        repo.set_status(lead.id, status)
    return lead.id


class Google:
    """`GET /calendars/primary/events` (4.P5) con estado editable."""

    def __init__(self, mock, items: list[dict[str, Any]]) -> None:
        self.items = items
        self.status = 200
        self.route = mock.get(GCAL_EVENTS).mock(side_effect=self._events)

    def _events(self, request: httpx.Request) -> httpx.Response:
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"code": self.status, "message": "boom"}})
        return httpx.Response(200, json={"kind": "calendar#events", "items": self.items})


class World:
    """Los mundos externos de Fase 4: Notion (con estado) y Google Calendar, con interruptor de caída."""

    def __init__(self, notion: NotionSim, google: Google) -> None:
        self.notion = notion
        self.google = google
        self.notion_status = 200

    def notion_handler(self, handler):
        def inner(request: httpx.Request, **kwargs: Any) -> httpx.Response:
            if self.notion_status != 200:
                return httpx.Response(self.notion_status, json={
                    "object": "error", "status": self.notion_status, "code": "internal_server_error",
                    "message": "boom"})
            return handler(request, **kwargs)

        return inner


# --- Fixtures --------------------------------------------------------------------------


@pytest.fixture
def clock():
    """Reloj congelado en el jueves 01/10 08:00 (lo pisan los tests con `clock.move_to`)."""
    with freeze_time(THURSDAY_8AM) as frozen:
        yield frozen


@pytest.fixture
def assistant(real_ports, clock, telegram, http_mock, settings):
    """Puertos reales de Fase 4 + Notion simulado con estado + Google Calendar mockeado."""
    settings.JARVIS_PORTS = {
        **VOICE_PORTS,
        "personal_context": "apps.personal.context.NotionPersonalContext",
        "personal_writer": "apps.personal.context.NotionPersonalContext",
    }
    settings.NOTION_TOKEN = "secret_e2e_token"
    settings.MONTHLY_BUDGET_USD = 10
    for nombre, db, activo in (
        ("Académico", DB_ACA, True), ("Compromisos y agenda", DB_COM, True), ("Trabajo", DB_TRA, True),
        ("Ideas", DB_IDEAS, False),
    ):
        NotionSource.objects.filter(nombre=nombre).update(database_id=db, activo=activo)
    configure_google(settings)
    save_credential()

    world = World(NotionSim(), Google(http_mock, [LLAMADA, CANCELADO]))
    sim = world.notion
    sim.pages[DB_ACA] = notion_load("query_academico")["results"]
    sim.pages[DB_COM] = notion_load("query_compromisos_p1")["results"]
    sim.pages[DB_TRA] = notion_load("query_trabajo")["results"]
    for method, url, handler in (
        (http_mock.get, rf"^{NOTION_API}/databases/(?P<db>[0-9a-f]{{32}})$", sim._retrieve),
        (http_mock.post, rf"^{NOTION_API}/pages$", sim._create),
        (http_mock.post, rf"^{NOTION_API}/databases/(?P<db>[0-9a-f]{{32}})/query$", sim._query),
    ):
        method(url__regex=url).mock(side_effect=world.notion_handler(handler))
    registry.reset()
    return world


@pytest.fixture
def llm(http_mock):
    """Anthropic con las respuestas que se le vayan cargando (en orden; la última se repite)."""
    return AnthropicMessages(http_mock, [haiku(SUMMARY)])


def set_answers(llm: AnthropicMessages, *answers: dict[str, Any]) -> None:
    llm.names = list(answers)
    llm.requests.clear()


def seed_brief_world() -> dict[str, int]:
    """4 leads sugeridos (el top 3 es 95/88/70) y una llamada para devolver."""
    ids = {name: make_lead(name, score) for name, score in
           (("Ferretería La Tuerca", 95), ("Panadería El Trigal", 88), ("Kiosco Sol", 70), ("Corralón Ruta 9", 40))}
    registry.get_call_log().record(
        Call(id=0, vapi_call_id="v-ana", duracion_seg=185, costo_usd=Decimal("0.14"), nombre="Ana Pérez",
             telefono="+5493472555111", resultado="callback_agendado", callback_pendiente=True,
             created_at=THURSDAY_8AM - timedelta(hours=20))
    )
    return ids


def run_brief():
    from apps.bot.tasks import daily_brief

    return daily_brief()


# --- Brief unificado -------------------------------------------------------------------


def test_brief_unificado_de_punta_a_punta(assistant, llm, telegram, http_mock):
    for port in ("lead_repository", "llm_client", "notifier", "personal_context", "personal_writer", "call_log"):
        assert not registry.is_fake(port), port
    ids = seed_brief_world()

    assert run_brief() is not None
    (sent,) = telegram.of("sendMessage")
    text = sent["text"]
    assert sent["chat_id"] == OWNER
    assert text.startswith("☀️ *Brief de leads y agenda* — jueves 01/10")

    # Resumen: lo redacta Haiku (una sola llamada, con los datos del día) y va primero.
    assert llm.route.call_count == 1
    (req,) = llm.requests
    assert req["model"] == "claude-haiku-4-5"
    for dato in ("Parcial Análisis II", "Dentista", "Llamada con cliente", "Ana Pérez", "Ferretería La Tuerca"):
        assert dato in req["messages"][0]["content"]
    assert "📝 Hoy tenés parcial y dentista.\nEl jueves entregás el TP.\nAna espera tu llamada." in text

    # Hoy = Notion (3 bases) + Google Calendar, todo el día primero y después por hora.
    today = text.split("📅 *Hoy*\n")[1].split("\n\n")[0].splitlines()
    assert today == [
        "• Leer apunte de Física (Académico)",
        "• 08:00 Factura enviada (Trabajo)",
        "• 10:00 Parcial Análisis II (Académico)",
        "• 11:00 Llamada con cliente (Calendario)",
        "• 15:00 Dentista (Compromisos y agenda)",
    ]
    assert "Reunión cancelada" not in text and "Turno cancelado" not in text and "TP Física entregado" not in text

    # Vencimientos: de mañana a hoy+7, con día; lo lejano (Final de Álgebra, 20/10) queda afuera.
    week = text.split("🗓 *Esta semana*\n")[1].split("\n\n")[0].splitlines()
    assert week == [
        "• vie 02/10 11:00 Llamar a cliente panadería (Trabajo)",
        "• sáb 03/10 23:59 Entrega TP Base de Datos (Académico)",
        "• lun 05/10 Cumple de mamá (Compromisos y agenda)",
    ]
    assert "Final de Álgebra" not in text

    # Top 3 leads por score (el 4º no entra) con sus botones, llamadas por devolver y gasto.
    leads = text.split("🎯 *Top leads*")[1].split("📌")[0]
    assert leads.index("Ferretería La Tuerca") < leads.index("Panadería El Trigal") < leads.index("Kiosco Sol")
    assert "Corralón Ruta 9" not in text
    callbacks = {b["callback_data"] for row in sent["reply_markup"]["inline_keyboard"] for b in row}
    assert f"lead:{ids['Ferretería La Tuerca']}:contactar" in callbacks
    assert not any(f"lead:{ids['Corralón Ruta 9']}:" in c for c in callbacks)
    assert "📌 *Para devolver* (1)" in text and "Ana Pérez" in text
    spent = costs.month_total()
    assert 0 < spent < Decimal("0.01")  # solo el resumen de Haiku
    assert "💰 Gasto del mes: USD 0,00 de 10,00" in text
    (cost,) = ApiCost.objects.all()
    assert cost.proveedor == "anthropic" and cost.usd == spent

    # Solo se habló con Notion (queries de lectura), Google Calendar, Anthropic y Telegram.
    assert hosts_called(http_mock) == {"api.notion.com", "www.googleapis.com", "api.anthropic.com", "api.telegram.org"}
    assert {m for m, _ in notion_calls(http_mock)} == {"POST"} and not notion_writes(http_mock)


def test_brief_es_de_lunes_a_viernes_07_30(settings):
    from celery.schedules import crontab

    entry = settings.CELERY_BEAT_SCHEDULE["daily_brief"]
    assert entry["task"] == "apps.bot.tasks.daily_brief"
    assert entry["schedule"] == crontab(hour=7, minute=30, day_of_week="mon-fri")


def test_brief_con_boton_de_lead_no_vuelve_a_llamar_al_llm(assistant, llm, telegram, client):
    ids = seed_brief_world()
    run_brief()
    sent = last_sent(telegram)
    assert llm.route.call_count == 1

    resp = post_webhook(client, owner_callback(f"lead:{ids['Kiosco Sol']}:descartar", as_incoming(sent)))
    assert resp.status_code == 200
    assert llm.route.call_count == 1  # el resumen se recupera del texto del mensaje
    (edit,) = telegram.of("editMessageText")
    assert "📝 Hoy tenés parcial y dentista." in edit["text"] and "📅 *Hoy*" in edit["text"]
    assert registry.get_lead_repository().get(ids["Kiosco Sol"]).status == LeadStatus.DESCARTADO


# --- El brief degrada por sección --------------------------------------------------------


def test_brief_sin_google_sigue_con_notion(assistant, llm, telegram):
    seed_brief_world()
    assistant.google.status = 403
    run_brief()
    text = last_sent(telegram)["text"]
    assert "Parcial Análisis II" in text and "Dentista" in text and "Llamada con cliente" not in text
    assert "No pude leer los vencimientos" not in text  # Notion sigue vivo: vencimientos normales
    assert "⚠️ No pude leer el calendario" in text  # 4.P6: aviso parcial en "Hoy"
    assert "Entrega TP Base de Datos" in text and "Ferretería La Tuerca" in text


def test_brief_sin_notion_sigue_con_el_calendario_y_el_crm(assistant, llm, telegram, http_mock):
    seed_brief_world()
    assistant.notion_status = 500
    run_brief()
    text = last_sent(telegram)["text"]
    assert "• 11:00 Llamada con cliente (Calendario)" in text
    assert "Parcial Análisis II" not in text
    assert "No pude leer los vencimientos" in text and "⚠️ No pude leer Notion" in text  # 4.P6
    assert "Ferretería La Tuerca" in text and "Ana Pérez" in text


@pytest.mark.parametrize(
    ("port", "seccion"),
    [("personal_context", "Notion ni el calendario"), ("call_log", "las llamadas"), ("lead_repository", "los leads")],
)
def test_puerto_caido_solo_degrada_su_seccion(assistant, llm, telegram, port, seccion):
    seed_brief_world()

    class Broken:
        def __getattr__(self, name):
            def boom(*a, **k):
                raise RuntimeError(f"{port} caído")

            return boom

    with registry.override(port, Broken()):
        assert run_brief() is not None
    text = last_sent(telegram)["text"]
    assert f"No pude leer {seccion}" in text
    assert text.count("No pude leer") == (2 if port == "personal_context" else 1)  # hoy + vencimientos
    assert "💰 Gasto del mes" in text  # el resto del brief sale igual
    if port != "lead_repository":
        assert "Ferretería La Tuerca" in text
    if port != "call_log":
        assert "Ana Pérez" in text
    if port != "personal_context":
        assert "Parcial Análisis II" in text


def test_brief_sin_presupuesto_sale_con_resumen_de_plantilla(assistant, llm, telegram):
    seed_brief_world()
    costs.track("anthropic:haiku", "gasto previo", "10")
    run_brief()
    text = last_sent(telegram)["text"]
    assert llm.route.call_count == 0
    assert "📝 Hoy tenés 5 cosas agendadas.\nVencimientos esta semana: 3.\nLeads para revisar: 3. Llamadas para devolver: 1." in text
    assert "Parcial Análisis II" in text and "USD 10,00 de 10,00" in text


def test_brief_con_el_llm_caido_sale_con_resumen_de_plantilla(assistant, llm, telegram):
    seed_brief_world()
    llm.route.mock(
        return_value=httpx.Response(
            400, json={"type": "error", "error": {"type": "invalid_request_error", "message": "boom"}}
        )
    )
    run_brief()
    text = last_sent(telegram)["text"]
    assert "📝 Hoy tenés 5 cosas agendadas." in text and "Parcial Análisis II" in text
    assert not ApiCost.objects.exists()


def test_brief_de_dia_tranquilo_no_llama_al_llm(assistant, llm, telegram):
    for source in NotionSource.objects.all():
        source.activo = False
        source.save()
    assistant.google.items = []
    run_brief()
    text = last_sent(telegram)["text"]
    assert llm.route.call_count == 0
    assert "Día tranquilo" in text and "Nada agendado para hoy." in text
    assert "Sin leads nuevos hoy." in text and "Para devolver" not in text


# --- Lenguaje natural por texto ------------------------------------------------------------


def test_recordame_el_tp_del_jueves_crea_la_pagina_en_notion(assistant, llm, telegram, http_mock, clock, client):
    clock.move_to(MONDAY_730)
    set_answers(llm, intent("recordatorio", titulo="Entregar el TP", fecha="2026-10-01"))

    assert say(client, "recordame el TP del jueves").status_code == 200

    # Haiku: una sola llamada, con el "Ahora" que resuelve "el jueves".
    assert llm.route.call_count == 1
    (req,) = llm.requests
    assert req["model"] == "claude-haiku-4-5"
    assert "Ahora: lunes 2026-09-28 07:30" in req["messages"][0]["content"]
    assert "recordame el TP del jueves" in req["messages"][0]["content"]

    # Notion: la página se crea en "Compromisos y agenda" (decisión [4.T2]), como todo el día.
    (body,) = notion_writes(http_mock)
    assert body["parent"] == {"database_id": DB_COM}
    assert body["properties"]["Nombre"]["title"][0]["text"]["content"] == "Entregar el TP"
    assert body["properties"]["Fecha"] == {"date": {"start": "2026-10-01"}}
    created = assistant.notion.pages[DB_COM][-1]
    assert created["parent"]["database_id"].replace("-", "") == DB_COM

    # Confirmación al owner y gasto de Haiku registrado.
    assert texts(telegram) == ["⏰ Anotado en Compromisos y agenda: «Entregar el TP» — jueves 01/10"]
    (cost,) = ApiCost.objects.all()
    assert cost.proveedor == "anthropic"

    # Lo creado sale en el próximo brief (4.P3 vació la caché de lectura), en "Esta semana".
    run_brief()
    brief = last_sent(telegram)["text"]
    assert "• jue 01/10 Entregar el TP (Compromisos y agenda)" in brief
    assert hosts_called(http_mock) == {"api.notion.com", "www.googleapis.com", "api.anthropic.com", "api.telegram.org"}


def test_recordatorio_con_hora_va_con_offset_de_cordoba(assistant, llm, telegram, http_mock, clock, client):
    clock.move_to(MONDAY_730)
    set_answers(llm, intent("recordatorio", titulo="Reunión con Ana", fecha="2026-10-01T15:30"))
    say(client, "anotá reunión con Ana el jueves a las 15:30")
    (body,) = notion_writes(http_mock)
    assert body["properties"]["Fecha"] == {"date": {"start": "2026-10-01T15:30:00-03:00"}}
    assert "jueves 01/10 15:30" in texts(telegram)[-1]


def test_idea_va_a_la_base_ideas(assistant, llm, telegram, http_mock, client):
    set_answers(llm, intent("idea", titulo="Turnero online para peluquerías"))
    say(client, "se me ocurrió un turnero online para peluquerías")
    (body,) = notion_writes(http_mock)
    assert body["parent"] == {"database_id": DB_IDEAS}
    assert body["properties"]["Idea"]["title"][0]["text"]["content"] == "Turnero online para peluquerías"
    assert texts(telegram) == ["💡 Anotado en Ideas: «Turnero online para peluquerías»"]


def test_notion_caido_avisa_y_no_reintenta(assistant, llm, telegram, http_mock, client):
    assistant.notion_status = 500
    set_answers(llm, intent("recordatorio", titulo="Pagar el monotributo", fecha="2026-10-05"))
    say(client, "recordame pagar el monotributo el lunes")
    assert len(notion_calls(http_mock)) == 1 and not assistant.notion.created  # sin reintentos
    assert texts(telegram)[-1].startswith("⚠️ No pude anotarlo en Compromisos y agenda")


def test_nota_de_lead_con_un_solo_match_se_guarda_sin_preguntar(assistant, llm, telegram, http_mock, client):
    lead_id = make_lead("Panadería El Trigal", 88)
    set_answers(llm, intent("nota_lead", lead="Trigal", texto="Quiere una web con turnos por WhatsApp"))
    say(client, "hablé con el Trigal, quiere una web con turnos por WhatsApp")

    (note,) = [i for i in registry.get_lead_repository().interactions(lead_id) if i.kind == InteractionKind.NOTA]
    assert note.text == "Quiere una web con turnos por WhatsApp" and note.extra == {"origen": "telegram"}
    (reply,) = telegram.of("sendMessage")
    assert reply["text"] == f"📝 Nota guardada en Panadería El Trigal (#{lead_id})."
    assert "reply_markup" not in reply
    assert not notion_calls(http_mock)
    # El lead no cambia de estado y nada se manda a terceros: solo Anthropic y Telegram (al owner).
    assert registry.get_lead_repository().get(lead_id).status == LeadStatus.SUGERIDO
    assert hosts_called(http_mock) == {"api.anthropic.com", "api.telegram.org"}
    assert {c["chat_id"] for c in telegram.of("sendMessage")} == {OWNER}


def test_nota_de_lead_con_varios_matches_pide_elegir(assistant, llm, telegram, http_mock, client):
    lopez1 = make_lead("Ferretería López", 60, localidad="Leones")
    lopez2 = make_lead("Kiosco López", 50, localidad="Marcos Juárez")
    other = make_lead("Panadería El Trigal", 88)
    set_answers(llm, intent("nota_lead", lead="López", texto="Pidió presupuesto de una landing"))
    say(client, "hablé con López, pidió presupuesto de una landing")

    (ask,) = telegram.of("sendMessage")
    assert "Encontré 2 leads con «López»" in ask["text"]
    buttons = [b for row in ask["reply_markup"]["inline_keyboard"] for b in row]
    picks = [b["callback_data"] for b in buttons if b["callback_data"].startswith("nl:nota:")]
    assert sorted(int(c.rsplit(":", 1)[1]) for c in picks) == sorted([lopez1, lopez2])
    assert buttons[-1]["callback_data"].startswith("nl:cancel:") and all(len(c) <= 64 for c in picks)
    repo = registry.get_lead_repository()
    assert not [i for i in repo.interactions(lopez1) + repo.interactions(lopez2) if i.kind == InteractionKind.NOTA]

    # Elige el segundo: la nota se guarda ahí (y solo ahí), el mensaje se edita y no quedan botones.
    chosen = next(c for c in picks if c.endswith(f":{lopez2}"))
    resp = post_webhook(client, owner_callback(chosen, as_incoming(ask)))
    assert resp.status_code == 200
    (edit,) = telegram.of("editMessageText")
    assert edit["text"] == f"📝 Nota guardada en Kiosco López (#{lopez2})."
    notes = [i.text for i in repo.interactions(lopez2) if i.kind == InteractionKind.NOTA]
    assert notes == ["Pidió presupuesto de una landing"]
    assert not [i for i in repo.interactions(lopez1) + repo.interactions(other) if i.kind == InteractionKind.NOTA]

    # Doble tap: la nota se consume al primer toque.
    post_webhook(client, owner_callback(chosen, as_incoming(ask)))
    assert len([i for i in repo.interactions(lopez2) if i.kind == InteractionKind.NOTA]) == 1
    assert telegram.of("answerCallbackQuery")[-1]["text"] == "Ya no está disponible"
    assert hosts_called(http_mock) == {"api.anthropic.com", "api.telegram.org"}


def test_nota_de_lead_con_varios_matches_se_puede_cancelar(assistant, llm, telegram, client):
    a, b = make_lead("Ferretería López"), make_lead("Kiosco López")
    set_answers(llm, intent("nota_lead", lead="López", texto="algo"))
    say(client, "nota sobre López: algo")
    (ask,) = telegram.of("sendMessage")
    cancel = next(
        x["callback_data"]
        for row in ask["reply_markup"]["inline_keyboard"]
        for x in row
        if x["callback_data"].startswith("nl:cancel:")
    )
    post_webhook(client, owner_callback(cancel, as_incoming(ask)))
    assert telegram.of("editMessageText")[-1]["text"] == "Nota cancelada."
    assert not InteractionModel.objects.filter(lead_id__in=[a, b], kind="nota").exists()


def test_nota_de_lead_sin_match_o_sin_nombre_no_guarda_nada(assistant, llm, telegram, client):
    make_lead("Panadería El Trigal")
    set_answers(llm, intent("nota_lead", lead="Inexistente", texto="x"), intent("nota_lead", texto="x"))
    say(client, "hablé con Inexistente")
    assert "No encontré leads con «Inexistente»" in texts(telegram)[-1]
    say(client, "anotá que quiere web")
    assert "¿De qué lead es la nota?" in texts(telegram)[-1]
    assert not InteractionModel.objects.filter(kind="nota").exists()


def test_pregunta_responde_con_notion_calendario_y_crm(assistant, llm, telegram, http_mock, client):
    make_lead("Ferretería La Tuerca", 95)
    registry.get_call_log().record(
        Call(id=0, vapi_call_id="v-ana", duracion_seg=60, costo_usd=Decimal("0.1"), nombre="Ana Pérez",
             callback_pendiente=True, created_at=THURSDAY_8AM - timedelta(hours=2))
    )
    answer = "Hoy tenés el parcial a las 10 y el dentista a las 15. Ana Pérez espera tu llamada."
    set_answers(llm, intent("pregunta", lead="Tuerca"), haiku(answer))
    say(client, "¿qué tengo hoy y a quién tengo que llamar?")

    assert llm.route.call_count == 2  # clasificar + responder
    context = llm.requests[1]["messages"][0]["content"]
    for dato in ("Parcial Análisis II", "Dentista", "Llamada con cliente", "Entrega TP Base de Datos",
                 "Ferretería La Tuerca", "Ana Pérez"):
        assert dato in context
    assert texts(telegram) == [answer]
    assert [c.proveedor for c in ApiCost.objects.order_by("id")] == ["anthropic"] * 2
    assert not notion_writes(http_mock)


@pytest.mark.parametrize("answer", [intent("otro"), haiku("no sé qué decir"), haiku("{roto")])
def test_mensaje_que_no_se_entiende_no_escribe_nada(assistant, llm, telegram, http_mock, client, answer):
    set_answers(llm, answer)
    say(client, "jajaja buenísimo")
    assert texts(telegram)[-1].startswith("🤔 No entendí")
    assert llm.route.call_count == 1  # sin reintentos: no se gasta de más
    assert not notion_calls(http_mock) and not InteractionModel.objects.exists()


# --- Audio / voz desactivada ---------------------------------------------------------------


@pytest.mark.parametrize("kind", ["voice", "audio"])
def test_audio_responde_voz_desactivada_sin_gastar_ni_transcribir(assistant, llm, telegram, http_mock, client, kind):
    resp = post_webhook(client, voice_update(kind))
    assert resp.status_code == 200
    (reply,) = telegram.of("sendMessage")
    assert reply["text"] == "🔇 La voz está desactivada por ahora. Escribime el mensaje como texto."
    assert reply["chat_id"] == OWNER
    assert llm.route.call_count == 0 and not ApiCost.objects.exists()
    assert not notion_calls(http_mock)
    assert hosts_called(http_mock) == {"api.telegram.org"}  # ni Anthropic ni stt/tts ni descarga del audio


def test_no_hay_comando_voz(assistant, telegram, client):
    say(client, "/voz on")
    assert texts(telegram) == ["No conozco /voz. Probá /help."]


# --- Presupuesto agotado -------------------------------------------------------------------


def test_sin_presupuesto_el_texto_libre_avisa_y_no_llama_a_nada(assistant, llm, telegram, http_mock, client):
    costs.track("anthropic:haiku", "gasto previo", "10")
    say(client, "recordame el TP del jueves")
    assert texts(telegram)[-1].startswith("💸 Se agotó el presupuesto de IA del mes")
    assert llm.route.call_count == 0 and not notion_calls(http_mock)
    assert costs.month_total() == Decimal("10")


def test_con_9_50_de_gasto_haiku_sigue_atendiendo(assistant, llm, telegram, http_mock, client):
    costs.track("vapi", "gasto previo", "9.50")  # Voz/Sonnet cortados, Haiku no (techo 10)
    set_answers(llm, intent("idea", titulo="Una idea"))
    say(client, "idea: una idea")
    assert texts(telegram) == ["💡 Anotado en Ideas: «Una idea»"]
    assert llm.route.call_count == 1 and len(notion_writes(http_mock)) == 1
    assert costs.month_total() < Decimal("10")


# --- Chat intruso ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "update",
    [
        owner_command("recordame el TP del jueves", chat_id=INTRUDER),
        owner_command("/pendientes", chat_id=INTRUDER),
        voice_update("voice", chat_id=INTRUDER),
        owner_callback("nl:nota:deadbeef:1", {"message_id": 1, "text": "x"}, chat_id=INTRUDER),
    ],
    ids=["texto", "comando", "voz", "boton"],
)
def test_chat_intruso_se_ignora_sin_responder_ni_gastar(assistant, llm, telegram, http_mock, client, update):
    lead_id = make_lead("Panadería El Trigal", 88)
    set_answers(llm, intent("recordatorio", titulo="x"))
    resp = post_webhook(client, update)
    assert resp.status_code == 200
    assert telegram.calls == [] and llm.route.call_count == 0 and not ApiCost.objects.exists()
    assert len(http_mock.calls) == 0
    assert not InteractionModel.objects.filter(lead_id=lead_id).exists()


def test_webhook_sin_secreto_correcto_no_procesa_texto_libre(assistant, llm, telegram, http_mock, client):
    resp = post_webhook(client, owner_command("recordame el TP del jueves"), secret="otro")
    assert resp.status_code == 403
    assert telegram.calls == [] and llm.route.call_count == 0 and not notion_calls(http_mock)


# --- Costos del mes completo ---------------------------------------------------------------


def test_costos_del_mes_completo_con_todas_las_fases_bajo_10_usd(assistant, llm, telegram, client):
    """Mide lo que cuesta cada acción de Fase 4 (llamadas reales al cliente con `usage` realista) y
    proyecta un mes: 22 briefs + 4 mensajes de texto por día (1 de cada 4, una pregunta = 2 llamadas).
    Fases 1-3 entran con el tope de gasto de su doc (Fase 2 USD 4, Fase 3 USD 2, prospección < USD 0,05)."""
    seed_brief_world()
    run_brief()
    brief_cost = costs.month_total()
    set_answers(llm, intent("recordatorio", titulo="x", fecha="2026-10-02"))
    say(client, "recordame x")
    classify_cost = costs.month_total() - brief_cost
    set_answers(llm, intent("pregunta"), haiku("respuesta", tokens_in=900, tokens_out=140))
    before = costs.month_total()
    say(client, "¿qué tengo hoy?")
    question_cost = costs.month_total() - before
    assert 0 < classify_cost < question_cost < Decimal("0.01") and 0 < brief_cost < Decimal("0.01")

    fase4 = 22 * brief_cost + 30 * 4 * (Decimal("0.75") * classify_cost + Decimal("0.25") * question_cost)
    fases_1_a_3 = Decimal("0.05") + Decimal("4") + Decimal("2")
    assert fase4 < Decimal("2")  # tope de fase del doc de Fase 4 (USD 0-2/mes)
    assert fase4 + fases_1_a_3 < costs.limit_for("anthropic:haiku")  # < USD 10: no hace falta recortar nada


def test_los_techos_de_gasto_cortan_voz_y_sonnet_pero_no_haiku(assistant):
    costs.track("vapi", "gasto previo", "9")
    assert not costs.allow("vapi", "0.60") and not costs.allow("anthropic:sonnet", "0.05")
    assert costs.allow("anthropic:haiku", "0.01")
    costs.track("anthropic:haiku", "gasto previo", "1")
    assert not costs.allow("anthropic:haiku", "0.01")  # ni Haiku pasa de USD 10


# --- Checklist legal (lo automatizable; el resto es parte humana) -------------------------


def test_legal_nada_se_manda_a_terceros_desde_el_asistente(assistant, llm, telegram, http_mock, client):
    """Ningún contacto saliente a leads (Ley 26.951): todos los flujos de Fase 4 solo hablan con
    Anthropic, Notion, Google Calendar y Telegram, y Telegram solo al chat del owner."""
    seed_brief_world()
    run_brief()
    for answer, message in (
        (intent("nota_lead", lead="Tuerca", texto="Interesado"), "hablé con la Tuerca, interesado"),
        (intent("recordatorio", titulo="Llamar a Ana", fecha="2026-10-02"), "recordame llamar a Ana mañana"),
        (intent("idea", titulo="Idea"), "idea: una idea"),
    ):
        set_answers(llm, answer)
        say(client, message)
    post_webhook(client, voice_update())
    assert hosts_called(http_mock) <= {"api.notion.com", "www.googleapis.com", "api.anthropic.com", "api.telegram.org"}
    assert {c["chat_id"] for c in telegram.of("sendMessage")} == {OWNER}
    assert all(c.get("chat_id", OWNER) == OWNER for _, c in telegram.calls)


def test_legal_notion_solo_crea_paginas_nunca_edita_ni_borra(assistant, llm, telegram, http_mock, client):
    set_answers(llm, intent("recordatorio", titulo="A", fecha="2026-10-02"), intent("idea", titulo="B"))
    say(client, "recordame A mañana")
    say(client, "idea: B")
    run_brief()
    for method, path in notion_calls(http_mock):
        assert method in ("GET", "POST"), (method, path)
        assert method == "POST" or path.startswith("/v1/databases/"), (method, path)


def test_legal_asistente_de_voz_se_presenta_y_avisa_que_graba():
    config = json.loads((ROOT / "apps" / "voice" / "assistant.json").read_text(encoding="utf-8"))
    assert config["firstMessageMode"] == "assistant-speaks-first"
    first = config["firstMessage"].lower()
    assert "asistente automático" in first and "grabada" in first


def test_legal_places_guarda_el_place_id_para_refrescar(real_ports):
    lead_id = make_lead("Kiosco Sol")
    assert LeadModel.objects.get(pk=lead_id).place_id == "p-Kiosco Sol"
