"""4.P1 — lectura de Notion con respuestas grabadas.

Las fixtures de `fixtures/notion/` son **armadas a mano** con el formato real de
`POST /v1/databases/{id}/query` (Notion-Version 2022-06-28, la que usa
`notion-client==2.5.0`): páginas de ejemplo de Académico (status), Compromisos y
agenda (select, rangos, UTC, paginación en 2 páginas) y Trabajo (título "Name",
checkbox "Hecho"). "Hoy" en todos los tests es jueves 2026-10-01 (Córdoba).
"""

import json
import logging
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx
from django.core.cache import cache
from django.core.exceptions import ValidationError

from apps.personal import notion
from apps.personal.context import NotionPersonalContext, PersonalReadError
from apps.personal.models import NotionSource, normalize_database_id
from core.contracts import PersonalContext, conformance, registry

CORDOBA = ZoneInfo("America/Argentina/Cordoba")
FIX = Path(__file__).parent / "fixtures" / "notion"
API = "https://api.notion.com/v1/databases"
DB_ACA = "0a1b2c3d4e5f60718293a4b5c6d7e8f9"
DB_COM = "1b2c3d4e5f60718293a4b5c6d7e8f90a"
DB_TRA = "2c3d4e5f60718293a4b5c6d7e8f90a1b"
NOW = datetime(2026, 10, 1, 8, 0, tzinfo=CORDOBA)

pytestmark = pytest.mark.django_db


def load(name: str) -> dict:
    return json.loads((FIX / f"{name}.json").read_text())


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
    NotionSource.objects.filter(nombre="Trabajo").update(database_id=DB_TRA, activo=True, prop_estado="Hecho")
    # "Rutina y hábitos" queda como en la semilla: sin id e inactiva.


def _compromisos(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content)
    page = "p2" if body.get("start_cursor") else "p1"
    return httpx.Response(200, json=load(f"query_compromisos_{page}"))


@pytest.fixture
def api(token, sources):
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as mock:
        routes = {
            "aca": mock.post(f"{API}/{DB_ACA}/query").mock(return_value=httpx.Response(200, json=load("query_academico"))),
            "com": mock.post(f"{API}/{DB_COM}/query").mock(side_effect=_compromisos),
            "tra": mock.post(f"{API}/{DB_TRA}/query").mock(return_value=httpx.Response(200, json=load("query_trabajo"))),
        }
        yield routes


def ctx(now=NOW) -> NotionPersonalContext:
    return NotionPersonalContext(now=now)


def calls(api) -> int:
    return sum(r.call_count for r in api.values())


# --- today_items / week_deadlines ----------------------------------------------


def test_today_items_ordenados_sin_terminados(api):
    items = ctx().today_items()
    assert [(i.titulo, i.base) for i in items] == [
        ("Viaje a Córdoba", "Compromisos y agenda"),     # rango 30/9–2/10, todo el día
        ("Leer apunte de Física", "Académico"),          # todo el día
        ("Reunión de consorcio", "Compromisos y agenda"),  # 12:00Z = 09:00 Córdoba
        ("Parcial Análisis II", "Académico"),            # 10:00
        ("Dentista", "Compromisos y agenda"),            # 15:00
    ]
    by_title = {i.titulo: i for i in items}
    assert by_title["Leer apunte de Física"].todo_el_dia is True
    assert by_title["Leer apunte de Física"].fecha == datetime(2026, 10, 1, 0, 0, tzinfo=CORDOBA)
    reunion = by_title["Reunión de consorcio"]
    assert reunion.todo_el_dia is False
    assert reunion.fecha.astimezone(CORDOBA).hour == 9
    assert by_title["Parcial Análisis II"].estado == "Pendiente"
    assert by_title["Dentista"].estado == "Confirmado"
    assert by_title["Dentista"].url.startswith("https://www.notion.so/Dentista-")
    assert by_title["Dentista"].id
    # terminados: status "Hecho" (Académico) y checkbox tildado (Trabajo)
    assert "TP Física entregado" not in by_title and "Factura enviada" not in by_title


def test_week_deadlines_de_manana_a_hoy_mas_7(api):
    items = ctx().week_deadlines()
    assert [i.titulo for i in items] == [
        "Viaje a Córdoba",              # vence 2/10 (fin del rango)
        "Llamar a cliente panadería",   # 2/10 11:00 (Trabajo, título "Name")
        "Entrega TP Base de Datos",     # 3/10 23:59
        "Cumple de mamá",               # 5/10
    ]
    viaje = items[0]
    assert viaje.fecha == datetime(2026, 10, 2, 0, 0, tzinfo=CORDOBA) and viaje.todo_el_dia
    fechas = [i.fecha for i in items]
    assert fechas == sorted(fechas)
    # Ni lo de hoy, ni "Listo" (select terminado), ni lo de más de 7 días.
    titulos = {i.titulo for i in items}
    assert not titulos & {"Dentista", "Turno cancelado", "Final de Álgebra", "Sin fecha"}


def test_limite_de_la_semana_es_hoy_mas_7(api):
    # 2026-10-13: "Final de Álgebra" (20/10) entra justo en hoy+7.
    items = ctx(datetime(2026, 10, 13, 20, 0, tzinfo=CORDOBA)).week_deadlines()
    assert [i.titulo for i in items] == ["Final de Álgebra"]
    assert ctx(datetime(2026, 10, 12, 20, 0, tzinfo=CORDOBA)).week_deadlines() == []


def test_dia_local_de_cordoba_no_utc(api):
    # 2026-10-02 01:00 UTC es todavía 1/10 22:00 en Córdoba.
    items = ctx(datetime(2026, 10, 2, 1, 0, tzinfo=ZoneInfo("UTC"))).today_items()
    assert "Dentista" in [i.titulo for i in items]


# --- request a Notion -------------------------------------------------------------


def test_request_con_version_token_y_filtro_de_fechas(api):
    ctx().today_items()
    req = api["aca"].calls[0].request
    assert req.headers["Authorization"] == "Bearer secret_test_token"
    assert req.headers["Notion-Version"] == "2022-06-28"
    body = json.loads(req.content)
    assert body["page_size"] == 100
    assert body["filter"] == {"and": [
        {"property": "Fecha", "date": {"on_or_after": "2026-08-31"}},
        {"property": "Fecha", "date": {"on_or_before": "2026-10-08"}},
    ]}


def test_paginacion_sigue_next_cursor(api):
    items = ctx().today_items()
    assert api["com"].call_count == 2
    first, second = (json.loads(c.request.content) for c in api["com"].calls)
    assert "start_cursor" not in first
    assert second["start_cursor"] == "c0ffee00-0000-4000-8000-00000000c002"
    # "Reunión de consorcio" y "Viaje a Córdoba" vienen en la segunda página.
    assert {"Reunión de consorcio", "Viaje a Córdoba"} <= {i.titulo for i in items}


def test_fuente_inactiva_no_se_consulta(api):
    ctx().today_items()
    assert calls(api) == 4  # aca + com(2) + tra; Rutina y hábitos no tiene id


# --- caché ---------------------------------------------------------------------


def test_segunda_llamada_no_pega_http(api):
    c = ctx()
    first = c.today_items()
    n = calls(api)
    assert c.today_items() == first
    c.week_deadlines()
    ctx().today_items()  # otra instancia, misma caché
    assert calls(api) == n


def test_clear_cache_fuerza_releer(api):
    c = ctx()
    c.today_items()
    n = calls(api)
    notion.clear_cache()
    c.today_items()
    assert calls(api) == 2 * n
    c.clear_cache()
    c.week_deadlines()
    assert calls(api) == 3 * n


def test_otro_dia_otra_clave(api):
    ctx().today_items()
    n = calls(api)
    ctx(datetime(2026, 10, 2, 8, 0, tzinfo=CORDOBA)).today_items()
    assert calls(api) == 2 * n


def test_cache_expira_a_los_10_minutos():
    assert notion.CACHE_TTL == 600


def test_editar_mapeo_cambia_la_clave(api):
    ctx().today_items()
    n = calls(api)
    NotionSource.objects.filter(nombre="Académico").update(estados_hechos="Hecho, En curso")
    items = ctx().today_items()
    assert api["aca"].call_count == 2 and calls(api) == n + 1
    assert "Leer apunte de Física" not in [i.titulo for i in items]


def test_error_de_notion_avisa_en_hoy_levanta_en_semana_y_no_se_cachea(token, sources, caplog):
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as mock:
        aca = mock.post(f"{API}/{DB_ACA}/query").mock(return_value=httpx.Response(
            401, json={"object": "error", "status": 401, "code": "unauthorized", "message": "API token is invalid."}))
        mock.post(f"{API}/{DB_COM}/query").mock(side_effect=_compromisos)
        mock.post(f"{API}/{DB_TRA}/query").mock(side_effect=httpx.ConnectError("sin red"))
        with caplog.at_level(logging.ERROR, logger="apps.personal.notion"):
            # Google sin autorizar no es un fallo: solo falla Notion → solo el aviso.
            assert [i.titulo for i in ctx().today_items()] == ["⚠️ No pude leer Notion"]
            with pytest.raises(PersonalReadError, match="Académico"):
                ctx().week_deadlines()
        assert "Académico" in caplog.text
        assert aca.call_count == 2  # el error no quedó en caché


# --- sin configurar ----------------------------------------------------------------


@respx.mock(assert_all_mocked=True)
def test_sin_token_listas_vacias_y_log(settings, sources, caplog):
    settings.NOTION_TOKEN = ""
    with caplog.at_level(logging.WARNING, logger="apps.personal.context"):
        assert ctx().today_items() == []
        assert ctx().week_deadlines() == []
    assert "NOTION_TOKEN" in caplog.text


@respx.mock(assert_all_mocked=True)
def test_sin_fuentes_activas_listas_vacias(token, caplog):
    with caplog.at_level(logging.INFO, logger="apps.personal.context"):
        assert ctx().today_items() == []
    assert "fuentes activas" in caplog.text


# --- parseo ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "value, expected, all_day",
    [
        ("2026-10-01", datetime(2026, 10, 1, 0, 0, tzinfo=CORDOBA), True),
        ("2026-10-01T15:00:00.000-03:00", datetime(2026, 10, 1, 15, 0, tzinfo=CORDOBA), False),
        ("2026-10-01T18:00:00.000Z", datetime(2026, 10, 1, 15, 0, tzinfo=CORDOBA), False),
        ("2026-10-01T15:00:00", datetime(2026, 10, 1, 15, 0, tzinfo=CORDOBA), False),
    ],
)
def test_parse_notion_date(value, expected, all_day):
    dt, flag = notion.parse_notion_date(value)
    assert dt == expected and dt.tzinfo is not None and flag is all_day


def test_parse_page_sin_titulo_ni_estado():
    source = NotionSource(nombre="X", prop_titulo="Título", prop_fecha="Cuándo", prop_estado="")
    page = {"id": "p1", "url": "u", "properties": {
        "Cosa": {"type": "title", "title": []},
        "Cuándo": {"type": "formula", "formula": {"type": "date", "date": {"start": "2026-10-01", "end": None}}},
    }}
    entry = notion.parse_page(page, source)
    assert entry.item.titulo == "(sin título)" and entry.item.estado == ""
    assert notion.parse_page({**page, "archived": True}, source) is None


# --- modelo / admin / semilla ------------------------------------------------------


def test_semilla_bases_inactivas():
    # 4 de 4.P1 + "Ideas" (4.P3); todas sin id e inactivas.
    rows = list(NotionSource.objects.values_list("nombre", "database_id", "activo", "escribible"))
    assert rows == [
        ("Académico", "", False, True),
        ("Compromisos y agenda", "", False, True),
        ("Trabajo", "", False, False),
        ("Rutina y hábitos", "", False, False),
        ("Ideas", "", False, True),
    ]


@pytest.mark.parametrize(
    "raw",
    [
        DB_ACA,
        "0a1b2c3d-4e5f-6071-8293-a4b5c6d7e8f9",
        f"https://www.notion.so/mi-vida/Acad-mico-{DB_ACA}?v=ffffffffffffffffffffffffffffffff",
        f"https://www.notion.so/{DB_ACA}?v=ffffffffffffffffffffffffffffffff&pvs=4",
    ],
)
def test_normalize_database_id(raw):
    assert normalize_database_id(raw) == DB_ACA


def test_clean_valida_id_y_activo():
    s = NotionSource(nombre="Ideas", activo=True)
    with pytest.raises(ValidationError):
        s.clean()
    s.database_id = f"https://www.notion.so/x/Ideas-{DB_TRA.upper()}?v=1"
    s.clean()
    assert s.database_id == DB_TRA
    with pytest.raises(ValidationError):
        NotionSource(nombre="Mal", database_id="no-es-un-id").clean()


def test_admin_lista_y_guardar_limpia_cache(admin_client, token, sources):
    assert admin_client.get("/admin/personal/notionsource/").status_code == 200
    gen = notion._generation()
    source = NotionSource.objects.get(nombre="Trabajo")
    resp = admin_client.post(f"/admin/personal/notionsource/{source.pk}/change/", {
        "nombre": "Trabajo", "database_id": f"https://www.notion.so/x/Trabajo-{DB_TRA}?v=1",
        "prop_titulo": "Name", "prop_fecha": "Fecha", "prop_estado": "Hecho",
        "estados_hechos": "Hecho", "activo": "on", "orden": "3",
    })
    assert resp.status_code == 302
    source.refresh_from_db()
    assert source.database_id == DB_TRA and source.prop_titulo == "Name"
    assert notion._generation() == gen + 1


# --- contrato ---------------------------------------------------------------------


def test_implementa_personal_context():
    assert isinstance(NotionPersonalContext(), PersonalContext)


def test_registry_con_dotted_path(settings):
    settings.JARVIS_PORTS = {"personal_context": "apps.personal.context.NotionPersonalContext"}
    registry.reset()
    try:
        assert isinstance(registry.get_personal_context(), NotionPersonalContext)
    finally:
        registry.reset()


@pytest.mark.parametrize("check", conformance.PERSONAL_CHECKS, ids=lambda f: f.__name__)
def test_conformance(check, token):
    # 4.P3: Notion simulado con estado (lo creado con POST /v1/pages sale en los query).
    from .notion_sim import DB_IDEAS, NotionSim

    NotionSource.objects.filter(nombre="Académico").update(database_id=DB_ACA, activo=True)
    NotionSource.objects.filter(nombre="Compromisos y agenda").update(database_id=DB_COM, activo=True)
    NotionSource.objects.filter(nombre="Ideas").update(database_id=DB_IDEAS)  # solo escritura
    with NotionSim() as sim:
        check(NotionPersonalContext(now=datetime(2026, 10, 1, 15, 0, tzinfo=CORDOBA)))
    assert sim.create.call_count == 3
