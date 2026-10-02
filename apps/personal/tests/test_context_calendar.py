"""4.P5: `today_items()` suma los eventos de Google Calendar a los de Notion.

Google va mockeado con respx (`GET .../events`); Notion, con las fixtures de `fixtures/notion`.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx
from django.core.cache import cache

from apps.personal import calendar as gcal
from apps.personal.context import NotionPersonalContext, PersonalReadError
from apps.personal.models import GoogleCredential, NotionSource
from apps.personal.tests.google_sim import ACCESS, configure, save_credential

CORDOBA = ZoneInfo("America/Argentina/Cordoba")
NOW = datetime(2026, 10, 1, 8, 0, tzinfo=CORDOBA)
EVENTS = f"{gcal.API}/calendars/primary/events"
NOTION_ACA = "https://api.notion.com/v1/databases/0a1b2c3d4e5f60718293a4b5c6d7e8f9/query"
FIX = Path(__file__).parent / "fixtures"

pytestmark = pytest.mark.django_db


def _events(*items: dict, **extra) -> httpx.Response:
    return httpx.Response(200, json={"kind": "calendar#events", "items": list(items), **extra})


LLAMADA = {  # 11:00 Córdoba
    "id": "ev1", "status": "confirmed", "summary": "Llamada con cliente",
    "start": {"dateTime": "2026-10-01T11:00:00-03:00"}, "end": {"dateTime": "2026-10-01T11:30:00-03:00"},
    "htmlLink": "https://www.google.com/calendar/event?eid=ev1", "description": "  Traer presupuesto  ",
}
CUMPLE = {
    "id": "ev2", "status": "confirmed", "summary": "Cumple de Ana",
    "start": {"date": "2026-10-01"}, "end": {"date": "2026-10-02"},
}
CANCELADO = {
    "id": "ev3", "status": "cancelled", "summary": "Cancelado",
    "start": {"dateTime": "2026-10-01T09:00:00-03:00"},
}
PARCIAL = {  # mismo título y hora que la página de Notion
    "id": "ev4", "status": "confirmed", "summary": "Parcial Análisis II",
    "start": {"dateTime": "2026-10-01T10:00:00-03:00"}, "end": {"dateTime": "2026-10-01T12:00:00-03:00"},
}


@pytest.fixture(autouse=True)
def _setup(settings):
    cache.clear()
    configure(settings)
    settings.NOTION_TOKEN = ""
    save_credential()
    yield
    cache.clear()


@pytest.fixture
def google():
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as mock:
        yield mock.get(EVENTS)


@pytest.fixture
def notion(settings):
    settings.NOTION_TOKEN = "secret_test_token"
    NotionSource.objects.filter(nombre="Académico").update(
        database_id="0a1b2c3d4e5f60718293a4b5c6d7e8f9", activo=True
    )
    body = json.loads((FIX / "notion" / "query_academico.json").read_text())
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as mock:
        mock.post(NOTION_ACA).mock(return_value=httpx.Response(200, json=body))
        yield mock


def ctx() -> NotionPersonalContext:
    return NotionPersonalContext(now=NOW)


def test_sin_notion_devuelve_los_eventos_ordenados(google):
    google.mock(return_value=_events(LLAMADA, CANCELADO, CUMPLE))
    items = ctx().today_items()
    assert [i.titulo for i in items] == ["Cumple de Ana", "Llamada con cliente"]  # todo el día primero
    cumple, llamada = items
    assert (cumple.base, cumple.todo_el_dia, cumple.fecha) == ("Calendario", True, datetime(2026, 10, 1, tzinfo=CORDOBA))
    assert llamada.todo_el_dia is False and llamada.fecha.astimezone(CORDOBA).hour == 11
    assert llamada.id == "gcal:ev1" and llamada.notas == "Traer presupuesto"
    assert llamada.url == "https://www.google.com/calendar/event?eid=ev1"


def test_request_a_google(google):
    google.mock(return_value=_events())
    ctx().today_items()
    req = google.calls.last.request
    assert req.headers["Authorization"] == f"Bearer {ACCESS}"
    q = req.url.params
    assert q["singleEvents"] == "true" and q["orderBy"] == "startTime"
    assert q["timeMin"] == "2026-10-01T00:00:00-03:00" and q["timeMax"] == "2026-10-02T00:00:00-03:00"


def test_mezcla_con_notion_por_fecha(google, notion):
    google.mock(return_value=_events(LLAMADA, CUMPLE))
    items = ctx().today_items()
    # Todo el día primero (a igual fecha, Notion antes que el calendario), después por hora.
    assert [(i.titulo, i.base) for i in items] == [
        ("Leer apunte de Física", "Académico"),
        ("Cumple de Ana", "Calendario"),
        ("Parcial Análisis II", "Académico"),   # 10:00
        ("Llamada con cliente", "Calendario"),  # 11:00
    ]


def test_duplicado_notion_calendario_se_cuenta_una_vez(google, notion):
    google.mock(return_value=_events(PARCIAL))
    items = ctx().today_items()
    assert [i.titulo for i in items].count("Parcial Análisis II") == 1
    assert next(i for i in items if i.titulo == "Parcial Análisis II").base == "Académico"


def test_cache_de_10_minutos_y_clear_cache(google):
    google.mock(return_value=_events(LLAMADA))
    c = ctx()
    c.today_items()
    c.today_items()
    assert google.call_count == 1
    c.clear_cache()
    c.today_items()
    assert google.call_count == 2


def test_items_devueltos_son_copias(google):
    google.mock(return_value=_events(LLAMADA))
    ctx().today_items()[0].titulo = "mutado"
    assert ctx().today_items()[0].titulo == "Llamada con cliente"


def test_paginacion(google):
    google.mock(side_effect=[_events(LLAMADA, nextPageToken="t2"), _events(CUMPLE)])
    assert len(ctx().today_items()) == 2
    assert google.calls.last.request.url.params["pageToken"] == "t2"


def test_sin_credencial_devuelve_notion_y_warning(google, notion, caplog):
    GoogleCredential.objects.all().delete()
    with caplog.at_level(logging.WARNING, logger="apps.personal.context"):
        items = ctx().today_items()
    assert google.call_count == 0
    assert items and {i.base for i in items} == {"Académico"}
    assert "Google Calendar sin autorizar" in caplog.text


AVISO_CAL = "⚠️ No pude leer el calendario"
AVISO_NOTION = "⚠️ No pude leer Notion"


def test_google_caido_devuelve_notion_mas_aviso_y_no_se_cachea(google, notion, caplog):
    google.mock(return_value=httpx.Response(500, json={"error": {"message": "boom"}}))
    with caplog.at_level(logging.WARNING, logger="apps.personal.context"):
        items = ctx().today_items()
    assert items[0].titulo == AVISO_CAL and items[0].base == "Aviso" and items[0].fecha is None
    assert {i.base for i in items[1:]} == {"Académico"} and len(items) > 1
    google.mock(return_value=_events(LLAMADA))
    titles = [i.titulo for i in ctx().today_items()]
    assert "Llamada con cliente" in titles and AVISO_CAL not in titles  # el fallo no quedó en caché


def test_notion_caido_devuelve_calendar_mas_aviso(google, notion):
    google.mock(return_value=_events(LLAMADA))
    notion.post(NOTION_ACA).mock(return_value=httpx.Response(500, json={}))
    items = ctx().today_items()
    assert [i.titulo for i in items] == [AVISO_NOTION, "Llamada con cliente"]


def test_ambos_caidos_levanta(google, notion):
    google.mock(side_effect=httpx.ConnectError("sin red"))
    notion.post(NOTION_ACA).mock(return_value=httpx.Response(500, json={}))
    with pytest.raises(PersonalReadError, match="Notion.*Calendar"):
        ctx().today_items()


def test_error_de_red_en_calendar_sin_notion_configurado_solo_avisa(google):
    """Notion sin token = no configurado (no es un fallo): solo falla Calendar."""
    google.mock(side_effect=httpx.ConnectError("sin red"))
    assert [i.titulo for i in ctx().today_items()] == [AVISO_CAL]


def test_sin_credencial_no_es_un_fallo(google):
    """Calendar sin autorizar = no configurado: 'hoy' sale sin eventos, sin levantar."""
    GoogleCredential.objects.all().delete()
    assert ctx().today_items() == []


def test_week_deadlines_sigue_siendo_solo_notion(google, notion):
    google.mock(return_value=_events(LLAMADA))
    ctx().week_deadlines()
    assert google.call_count == 0


def test_evento_sin_titulo_y_evento_sin_inicio(google):
    google.mock(return_value=_events({"id": "x", "start": {"dateTime": "2026-10-01T12:00:00-03:00"}}, {"id": "y"}))
    assert [i.titulo for i in ctx().today_items()] == ["(sin título)"]
