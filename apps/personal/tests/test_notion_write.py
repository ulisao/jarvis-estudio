"""4.P3 — escritura en Notion, solo creación.

Respuestas grabadas en `fixtures/notion/` (`database_*.json` = `GET /v1/databases/{id}`,
`page_created.json` = `POST /v1/pages`, `error_*.json`), **armadas a mano** con el formato
real de la API 2022-06-28; `notion_sim.NotionSim` las sirve con estado sobre respx.
"Hoy" = jueves 2026-10-01 (Córdoba).
"""

import inspect
import json
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx
from django.core.cache import cache

from apps.personal import notion, notion_write
from apps.personal.context import NotionPersonalContext
from apps.personal.models import NotionSource
from apps.personal.notion_write import (
    CreateOnlyNotionClient,
    ForbiddenNotionCall,
    NotionNotConfigured,
    NotionWriteError,
    NotionWriter,
)
from core.contracts import Item, PersonalContext, PersonalWriter, registry

from .notion_sim import API, DB_ACA, DB_COM, DB_IDEAS, DB_TRA, NotionSim, load

CORDOBA = ZoneInfo("America/Argentina/Cordoba")
NOW = datetime(2026, 10, 1, 15, 0, tzinfo=CORDOBA)

pytestmark = pytest.mark.django_db

# Lo único que el código de escritura puede pedirle a Notion (+ el query de lectura de 4.P1).
CREATE = ("POST", "/v1/pages")
SCHEMA = re.compile(r"^/v1/databases/[0-9a-f]{32}$")
QUERY = re.compile(r"^/v1/databases/[0-9a-f]{32}/query$")


@pytest.fixture(autouse=True)
def _clean_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def token(settings):
    settings.NOTION_TOKEN = "secret_test_token"


@pytest.fixture
def sources():
    NotionSource.objects.filter(nombre="Académico").update(database_id=DB_ACA, activo=True)
    NotionSource.objects.filter(nombre="Compromisos y agenda").update(database_id=DB_COM, activo=True)
    NotionSource.objects.filter(nombre="Trabajo").update(database_id=DB_TRA, activo=True)
    NotionSource.objects.filter(nombre="Ideas").update(database_id=DB_IDEAS)


@pytest.fixture
def sim(token, sources):
    with NotionSim() as s:
        yield s


def ctx() -> NotionPersonalContext:
    return NotionPersonalContext(now=NOW)


# --- lo que se manda ----------------------------------------------------------------


def test_crea_pagina_con_titulo_fecha_y_notas(sim):
    item = ctx().add_item("Compromisos y agenda", "Dentista", fecha=NOW, notas="llevar orden")
    req = sim.create.calls[0].request
    assert req.headers["Authorization"] == "Bearer secret_test_token"
    assert req.headers["Notion-Version"] == "2022-06-28"
    assert json.loads(req.content) == {
        "parent": {"database_id": DB_COM},
        "properties": {
            "Nombre": {"title": [{"type": "text", "text": {"content": "Dentista"}}]},
            "Fecha": {"date": {"start": "2026-10-01T15:00:00-03:00"}},
        },
        "children": [{"object": "block", "type": "paragraph", "paragraph": {
            "rich_text": [{"type": "text", "text": {"content": "llevar orden"}}]}}],
    }
    assert isinstance(item, Item)
    assert (item.titulo, item.base, item.fecha, item.todo_el_dia, item.notas) == (
        "Dentista", "Compromisos y agenda", NOW, False, "llevar orden")
    assert item.id == "0000c0ff-ee00-4000-8000-000000000001"
    assert item.url.startswith("https://www.notion.so/Dentista-")


def test_no_setea_estado_y_usa_la_propiedad_titulo_real(sim):
    # Académico tiene "Estado" (status): no se manda, queda el default de Notion.
    ctx().add_item("Académico", "Entrega TP", fecha=NOW + timedelta(days=2))
    body = sim.created[0]
    assert set(body["properties"]) == {"Nombre", "Fecha"}
    assert "children" not in body
    # Ideas: la propiedad título se llama "Idea" (no "Nombre"); se descubre del schema.
    ctx().add_item("Ideas", "App para turnos del consorcio")
    assert sim.created[1]["properties"] == {
        "Idea": {"title": [{"type": "text", "text": {"content": "App para turnos del consorcio"}}]}}


@pytest.mark.parametrize("fecha, start, all_day", [
    (date(2026, 10, 3), "2026-10-03", True),
    (datetime(2026, 10, 3, 0, 0, tzinfo=CORDOBA), "2026-10-03", True),
    (datetime(2026, 10, 3, 12, 30, tzinfo=ZoneInfo("UTC")), "2026-10-03T09:30:00-03:00", False),
])
def test_formato_de_fecha(sim, fecha, start, all_day):
    item = ctx().add_item("Académico", "Parcial", fecha=fecha)
    assert sim.created[0]["properties"]["Fecha"] == {"date": {"start": start}}
    assert item.todo_el_dia is all_day and item.fecha.tzinfo is not None


def test_fecha_naive_es_value_error(sim):
    with pytest.raises(ValueError, match="aware"):
        ctx().add_item("Académico", "Parcial", fecha=datetime(2026, 10, 3, 10, 0))
    assert sim.create.call_count == 0


def test_base_sin_propiedad_fecha_la_pone_en_las_notas(sim):
    ctx().add_item("Ideas", "Charla", fecha=date(2026, 10, 9), notas="con Ana")
    body = sim.created[0]
    assert set(body["properties"]) == {"Idea"}
    assert body["children"][0]["paragraph"]["rich_text"][0]["text"]["content"] == "Fecha: 2026-10-09\ncon Ana"


def test_notas_largas_se_parten_en_trozos_de_2000(sim):
    ctx().add_item("Ideas", "Larga", notas="x" * 4500)
    parts = sim.created[0]["children"][0]["paragraph"]["rich_text"]
    assert [len(p["text"]["content"]) for p in parts] == [2000, 2000, 500]


# --- nombres de base -------------------------------------------------------------


@pytest.mark.parametrize("base, esperado", [
    ("Compromisos", "Compromisos y agenda"),
    ("compromisos y agenda", "Compromisos y agenda"),
    ("agenda", "Compromisos y agenda"),
    ("recordatorio", "Compromisos y agenda"),
    ("Academico", "Académico"),
    ("ACADÉMICO", "Académico"),
    ("idea", "Ideas"),
    (" Ideas ", "Ideas"),
])
def test_alias_de_bases(sim, base, esperado):
    assert ctx().add_item(base, "algo").base == esperado


@pytest.mark.parametrize("base, msg", [
    ("Trabajo", "solo de lectura"),
    ("Rutina y hábitos", "solo de lectura"),
    ("Cualquiera", "No conozco"),
])
def test_base_no_escribible_o_desconocida(sim, base, msg):
    with pytest.raises(ValueError, match=msg) as exc:
        ctx().add_item(base, "algo")
    assert "Académico, Compromisos y agenda, Ideas" in str(exc.value)
    assert sim.router.calls.call_count == 0


def test_titulo_vacio(sim):
    with pytest.raises(ValueError):
        ctx().add_item("Ideas", "   ")


# --- sin configurar / errores ------------------------------------------------------


@respx.mock(assert_all_mocked=True)
def test_sin_token(settings, sources):
    settings.NOTION_TOKEN = ""
    with pytest.raises(NotionNotConfigured, match="NOTION_TOKEN"):
        ctx().add_item("Ideas", "algo")


@respx.mock(assert_all_mocked=True)
def test_base_sin_id(token):
    with pytest.raises(NotionNotConfigured, match="Ideas"):
        ctx().add_item("Ideas", "algo")
    assert issubclass(NotionNotConfigured, NotionWriteError)


def test_base_no_compartida_con_la_integracion(token, sources):
    with NotionSim(schemas={}) as sim:
        gen = notion._generation()
        with pytest.raises(NotionWriteError, match="404"):
            ctx().add_item("Ideas", "algo")
    assert sim.create.call_count == 0
    assert notion._generation() == gen  # no se creó nada, no se vacía la caché


def test_error_de_validacion_y_de_red(token, sources):
    with respx.mock(assert_all_mocked=True) as mock:
        mock.get(f"{API}/databases/{DB_COM}").mock(return_value=httpx.Response(200, json=load("database_compromisos")))
        post = mock.post(f"{API}/pages")
        post.mock(return_value=httpx.Response(400, json=load("error_validation_400")))
        with pytest.raises(NotionWriteError, match="400.*Fecha is not a property"):
            ctx().add_item("Compromisos", "algo", fecha=NOW)
        post.mock(side_effect=httpx.ConnectError("sin red"))
        with pytest.raises(NotionWriteError, match="no respondió"):
            ctx().add_item("Compromisos", "algo")


# --- lo creado se ve en la lectura ----------------------------------------------------


def test_despues_de_crear_se_vacia_la_cache_y_aparece(sim):
    c = ctx()
    assert c.today_items() == []
    queries = sim.query.call_count
    c.today_items()
    assert sim.query.call_count == queries  # cacheado
    c.add_item("Compromisos", "Dentista", fecha=NOW + timedelta(hours=1))
    assert [i.titulo for i in c.today_items()] == ["Dentista"]
    assert sim.query.call_count > queries


def test_registry_personal_writer_con_dotted_path(settings):
    settings.JARVIS_PORTS = {
        "personal_context": "apps.personal.context.NotionPersonalContext",
        "personal_writer": "apps.personal.context.NotionPersonalContext",
    }
    registry.reset()
    try:
        writer = registry.get_personal_writer()
        assert isinstance(writer, NotionPersonalContext)
        assert isinstance(writer, PersonalWriter) and isinstance(writer, PersonalContext)
    finally:
        registry.reset()


def test_notion_writer_suelto_implementa_personal_writer():
    assert isinstance(NotionWriter(), PersonalWriter)


# --- criterio de aceptación: solo endpoints de creación ---------------------------


def test_suite_de_escritura_solo_usa_post_pages_y_lecturas(sim):
    """Todo lo que se le pide a Notion al escribir (y leer después) es POST /v1/pages o lectura."""
    c = ctx()
    c.add_item("Académico", "Entrega TP", fecha=NOW + timedelta(days=2))
    c.add_item("Compromisos", "Dentista", fecha=NOW, notas="llevar orden")
    c.add_item("Ideas", "Idea sin fecha", fecha=date(2026, 10, 9), notas="n" * 2500)
    c.today_items()
    c.week_deadlines()
    reqs = sim.requests()
    assert reqs.count(CREATE) == 3
    for method, path in reqs:
        assert (method, path) == CREATE or (method == "GET" and SCHEMA.match(path)) or (
            method == "POST" and QUERY.match(path)), f"llamada no permitida: {method} {path}"
    # La escritura en sí (sin la lectura de 4.P1): leer el schema y crear, nada más.
    assert reqs[:6] == [("GET", f"/v1/databases/{db}") if i % 2 == 0 else CREATE
                        for i, db in enumerate([DB_ACA, DB_ACA, DB_COM, DB_COM, DB_IDEAS, DB_IDEAS])]


@pytest.mark.parametrize("method, path", [
    ("PATCH", "/v1/pages/0000c0ffee0040008000000000000001"),
    ("DELETE", "/v1/blocks/0000c0ffee0040008000000000000001"),
    ("PATCH", f"/v1/databases/{DB_COM}"),
    ("PATCH", "/v1/blocks/0000c0ffee0040008000000000000001/children"),
    ("POST", f"/v1/databases/{DB_COM}/query"),
    ("POST", "/v1/databases"),
    ("GET", "/v1/pages"),
    ("POST", "/v1/pages/0000c0ffee0040008000000000000001"),
])
def test_cliente_rechaza_todo_lo_que_no_es_crear(method, path):
    with respx.mock(assert_all_mocked=True) as mock:
        client = CreateOnlyNotionClient("secret_test_token")
        assert not client.is_allowed(method, path)
        with pytest.raises(ForbiddenNotionCall):
            client._send(method, path, {})
        assert mock.calls.call_count == 0  # ni siquiera sale a la red


def test_lista_blanca_exacta():
    allowed = [(m, rx.pattern) for m, rx in CreateOnlyNotionClient.ALLOWED]
    assert allowed == [("GET", r"^/v1/databases/[0-9a-f]{32}$"), ("POST", r"^/v1/pages$")]
    assert CreateOnlyNotionClient.is_allowed("POST", "/v1/pages")
    assert CreateOnlyNotionClient.is_allowed("GET", f"/v1/databases/{DB_IDEAS}")


def test_codigo_de_escritura_no_menciona_editar_ni_borrar():
    source = inspect.getsource(notion_write)
    for forbidden in ("PATCH", "DELETE", "pages.update", "blocks.delete", "databases.update",
                      "blocks.children", "archived", "in_trash", "notion_client"):
        assert forbidden not in source, forbidden
    # Métodos de httpx que no sean `request` (el único uso, filtrado por la lista blanca).
    assert not re.search(r"_http\.(patch|delete|put|post|get)\(", source)
