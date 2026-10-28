"""11.E2 — adaptadores DB de los puertos personales (con fakes y freezegun)."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from apps.consultas.models import Consulta
from apps.estudio import adapters
from apps.estudio.adapters import DbPersonalContext, DbWorkPlanWriter
from apps.estudio.models import Compromiso, Idea, PlanTrabajo, Tarea
from apps.personal.notion import PersonalReadError
from core.contracts import Item, PersonalContext, PersonalWriter, WorkPlanWriter, conformance, registry
from core.contracts.fakes import FakePersonalContext

pytestmark = pytest.mark.django_db
CORDOBA = ZoneInfo("America/Argentina/Cordoba")
NOW = datetime(2026, 10, 1, 15, 0, tzinfo=CORDOBA)


@pytest.fixture(autouse=True)
def _panel(settings):
    settings.PANEL_BASE_URL = "https://panel.ejemplo.com"


class NotionRoto:
    """Notion simulado que falla al leer."""

    def today_items(self):
        raise PersonalReadError("no pude leer Notion")

    week_deadlines = today_items

    def add_item(self, *a, **kw):
        raise AssertionError("no debería escribir")


def ctx(notion=None, now=NOW):
    return DbPersonalContext(notion=notion or FakePersonalContext(now=now), now=now)


# --- conformance ------------------------------------------------------------------


@pytest.mark.parametrize("check", conformance.PERSONAL_CHECKS, ids=lambda f: f.__name__)
def test_personal_conformance(check):
    check(ctx())


@pytest.mark.parametrize("check", conformance.WORK_PLAN_WRITER_CHECKS, ids=lambda f: f.__name__)
def test_work_plan_conformance(check):
    check(DbWorkPlanWriter())


def test_cumple_los_protocolos():
    assert isinstance(DbPersonalContext(), PersonalContext)
    assert isinstance(DbPersonalContext(), PersonalWriter)
    assert isinstance(DbWorkPlanWriter(), WorkPlanWriter)


def test_el_registry_construye_los_adaptadores_sin_argumentos(settings):
    settings.JARVIS_PORTS = {
        "personal_context": "apps.estudio.adapters.DbPersonalContext",
        "personal_writer": "apps.estudio.adapters.DbPersonalContext",
        "work_plan_writer": "apps.estudio.adapters.DbWorkPlanWriter",
    }
    registry.reset()
    try:
        assert isinstance(registry.get_personal_context(), DbPersonalContext)
        assert isinstance(registry.get_personal_writer(), DbPersonalContext)
        assert isinstance(registry.get_work_plan_writer(), DbWorkPlanWriter)
    finally:
        registry.reset()


# --- lectura: hoy -----------------------------------------------------------------


def test_today_items_tareas_y_compromisos_de_la_base():
    Tarea.objects.create(titulo="Facturar", fecha=date(2026, 10, 1))
    Tarea.objects.create(titulo="Reunión", fecha=date(2026, 10, 1), hora=time(10, 30), estado="en_curso")
    Compromiso.objects.create(titulo="Dentista", inicio=datetime(2026, 10, 1, 16, tzinfo=CORDOBA), lugar="Centro")
    Compromiso.objects.create(titulo="Feriado", inicio=datetime(2026, 10, 1, 0, tzinfo=CORDOBA), todo_el_dia=True)
    items = ctx().today_items()
    assert [i.titulo for i in items] == ["Facturar", "Feriado", "Reunión", "Dentista"]
    facturar, feriado, reunion, dentista = items
    assert facturar.todo_el_dia and facturar.fecha == datetime(2026, 10, 1, 0, tzinfo=CORDOBA)
    assert facturar.base == "Trabajo" and facturar.estado == "Pendiente"
    assert reunion.fecha == datetime(2026, 10, 1, 10, 30, tzinfo=CORDOBA) and not reunion.todo_el_dia
    assert feriado.todo_el_dia and feriado.base == "Compromisos y agenda"
    assert dentista.base == "Compromisos y agenda" and dentista.fecha == datetime(2026, 10, 1, 16, tzinfo=CORDOBA)


def test_today_items_excluye_hechas_otros_dias_y_sin_fecha():
    Tarea.objects.create(titulo="Hecha", fecha=date(2026, 10, 1), estado="hecha")
    Tarea.objects.create(titulo="Mañana", fecha=date(2026, 10, 2))
    Tarea.objects.create(titulo="Sin fecha")
    Compromiso.objects.create(titulo="Ayer", inicio=datetime(2026, 9, 30, 12, tzinfo=CORDOBA))
    assert ctx().today_items() == []


def test_today_items_usa_el_dia_de_cordoba_no_el_utc():
    # 22:00 de Córdoba = 01:00 UTC del 2 de octubre.
    Compromiso.objects.create(titulo="Cena", inicio=datetime(2026, 10, 1, 22, tzinfo=CORDOBA))
    assert [i.titulo for i in ctx().today_items()] == ["Cena"]


def test_items_apuntan_al_panel():
    t = Tarea.objects.create(titulo="Facturar", fecha=date(2026, 10, 1))
    c = Compromiso.objects.create(titulo="Dentista", inicio=datetime(2026, 10, 1, 16, tzinfo=CORDOBA))
    tarea, compromiso = sorted(ctx().today_items(), key=lambda i: i.titulo, reverse=True)
    assert tarea.url == "https://panel.ejemplo.com/panel/agenda/" and tarea.id == str(t.pk)
    assert compromiso.url == "https://panel.ejemplo.com/panel/agenda/" and compromiso.id == str(c.pk)


def test_today_items_suma_notion_sin_las_bases_migradas():
    notion = FakePersonalContext(
        items=[
            Item(titulo="Entrega TP", base="Académico", fecha=NOW),
            Item(titulo="Clase", base="Calendario", fecha=NOW + timedelta(hours=1)),
            Item(titulo="Viejo de Notion", base="Trabajo", fecha=NOW),
            Item(titulo="Viejo compromiso", base="Compromisos y agenda", fecha=NOW),
            Item(titulo="Vieja idea", base="Ideas", fecha=NOW),
        ],
        now=NOW,
    )
    Tarea.objects.create(titulo="De la base", fecha=date(2026, 10, 1), hora=time(9))
    assert [i.titulo for i in ctx(notion).today_items()] == ["De la base", "Entrega TP", "Clase"]


def test_today_items_un_evento_repetido_se_cuenta_una_vez():
    notion = FakePersonalContext(items=[Item(titulo="dentista", base="Calendario", fecha=NOW)], now=NOW)
    Compromiso.objects.create(titulo="Dentista", inicio=NOW)
    assert [i.titulo for i in ctx(notion).today_items()] == ["Dentista"]


def test_si_notion_falla_sigue_con_la_base_y_avisa():
    Tarea.objects.create(titulo="Facturar", fecha=date(2026, 10, 1))
    items = ctx(NotionRoto()).today_items()
    assert [i.titulo for i in items] == ["⚠️ No pude leer Notion", "Facturar"]
    assert items[0].base == "Aviso" and items[0].estado == "error"


# --- lectura: semana --------------------------------------------------------------


def test_week_deadlines_de_manana_a_hoy_mas_7():
    Tarea.objects.create(titulo="Hoy", fecha=date(2026, 10, 1))
    Tarea.objects.create(titulo="Mañana", fecha=date(2026, 10, 2))
    Tarea.objects.create(titulo="En 7", fecha=date(2026, 10, 8), hora=time(9))
    Tarea.objects.create(titulo="En 8", fecha=date(2026, 10, 9))
    Tarea.objects.create(titulo="Hecha", fecha=date(2026, 10, 3), estado="hecha")
    Compromiso.objects.create(titulo="Reunión", inicio=datetime(2026, 10, 5, 11, tzinfo=CORDOBA))
    Compromiso.objects.create(titulo="Lejos", inicio=datetime(2026, 10, 20, 11, tzinfo=CORDOBA))
    notion = FakePersonalContext(
        items=[
            Item(titulo="Entrega TP", base="Académico", fecha=NOW + timedelta(days=3)),
            Item(titulo="Viejo", base="Trabajo", fecha=NOW + timedelta(days=3)),
        ],
        now=NOW,
    )
    assert [i.titulo for i in ctx(notion).week_deadlines()] == ["Mañana", "Entrega TP", "Reunión", "En 7"]


def test_week_deadlines_si_notion_falla_avisa():
    Tarea.objects.create(titulo="Mañana", fecha=date(2026, 10, 2))
    assert [i.titulo for i in ctx(NotionRoto()).week_deadlines()] == ["⚠️ No pude leer Notion", "Mañana"]


# --- escritura --------------------------------------------------------------------


def test_add_item_ideas_crea_idea():
    item = ctx().add_item("Ideas", "Sorteo en Instagram", notas="con premio")
    idea = Idea.objects.get()
    assert (idea.titulo, idea.notas) == ("Sorteo en Instagram", "con premio")
    assert item.base == "Ideas" and item.titulo == "Sorteo en Instagram" and item.notas == "con premio"
    assert item.id == str(idea.pk) and item.url == "https://panel.ejemplo.com/panel/ideas/"


@pytest.mark.parametrize("base", ["Compromisos y agenda", "Compromisos", "compromiso", "agenda", "Recordatorios"])
def test_add_item_compromisos_con_fecha(base):
    item = ctx().add_item(base, "Dentista", fecha=NOW, notas="llevar orden")
    c = Compromiso.objects.get()
    assert c.titulo == "Dentista" and c.inicio == NOW and not c.todo_el_dia and c.notas == "llevar orden"
    assert item.base == "Compromisos y agenda" and item.fecha == NOW and not item.todo_el_dia
    assert item.url == "https://panel.ejemplo.com/panel/agenda/"


def test_add_item_compromiso_a_medianoche_es_todo_el_dia():
    item = ctx().add_item("Compromisos", "Feriado", fecha=datetime(2026, 10, 12, 0, tzinfo=CORDOBA))
    assert Compromiso.objects.get().todo_el_dia and item.todo_el_dia


def test_add_item_compromiso_sin_fecha_queda_hoy_todo_el_dia():
    ctx().add_item("Compromisos", "Algo")
    c = Compromiso.objects.get()
    assert c.todo_el_dia and c.inicio == datetime(2026, 10, 1, 0, tzinfo=CORDOBA)


def test_add_item_trabajo_crea_tarea_con_fecha_y_hora():
    item = ctx().add_item("Trabajo", "Entregar web", fecha=datetime(2026, 10, 3, 9, 30, tzinfo=CORDOBA))
    t = Tarea.objects.get()
    assert (t.titulo, t.fecha, t.hora, t.estado) == ("Entregar web", date(2026, 10, 3), time(9, 30), "pendiente")
    assert item.base == "Trabajo" and item.fecha == datetime(2026, 10, 3, 9, 30, tzinfo=CORDOBA)


def test_add_item_trabajo_a_medianoche_queda_sin_hora():
    item = ctx().add_item("Trabajo", "Entregar web", fecha=datetime(2026, 10, 3, 0, tzinfo=CORDOBA))
    t = Tarea.objects.get()
    assert t.hora is None and item.todo_el_dia


def test_add_item_trabajo_sin_fecha():
    item = ctx().add_item("Trabajo", "Pensar")
    assert Tarea.objects.get().fecha is None and item.fecha is None


def test_add_item_otra_base_delega_en_notion():
    notion = FakePersonalContext(now=NOW)
    item = ctx(notion).add_item("Académico", "Entrega TP", fecha=NOW, notas="n")
    assert [i.titulo for i in notion.created] == ["Entrega TP"]
    assert item.base == "Académico"
    assert not Tarea.objects.exists() and not Compromiso.objects.exists() and not Idea.objects.exists()


def test_add_item_titulo_vacio_y_fecha_naive():
    with pytest.raises(ValueError):
        ctx().add_item("Ideas", "   ")
    with pytest.raises(ValueError):
        ctx().add_item("Trabajo", "x", fecha=datetime(2026, 10, 1, 9))


# --- planes -----------------------------------------------------------------------


def test_publish_crea_plan_y_devuelve_url_del_panel():
    url = DbWorkPlanWriter().publish(
        "Plan — Sol — web", "# Plan\n\n- paso", propiedades={"Nombre": "Ana", "Estado": "incompleto"}
    )
    p = PlanTrabajo.objects.get()
    assert url == f"https://panel.ejemplo.com/panel/consultas/planes/{p.pk}/"
    assert (p.titulo, p.markdown, p.estado) == ("Plan — Sol — web", "# Plan\n\n- paso", "incompleto")
    assert p.propiedades == {"Nombre": "Ana", "Estado": "incompleto"}


def test_publish_estado_por_defecto_o_invalido_es_nuevo():
    w = DbWorkPlanWriter()
    w.publish("A", "x")
    w.publish("B", "x", propiedades={"Estado": "cualquiera"})
    w.publish("C", "x", propiedades={"Estado": " Enviado "})
    assert list(PlanTrabajo.objects.order_by("id").values_list("estado", flat=True)) == ["nuevo", "nuevo", "enviado"]


def test_publish_liga_la_consulta_mas_reciente_por_nombre_y_negocio():
    Consulta.objects.create(nombre="Ana", negocio="Sol", contacto="1")
    nueva = Consulta.objects.create(nombre="Ana", negocio="Sol", contacto="1")
    Consulta.objects.create(nombre="Ana", negocio="Luna", contacto="1")
    DbWorkPlanWriter().publish("Plan", "x", propiedades={"Nombre": "Ana", "Negocio": "Sol"})
    assert PlanTrabajo.objects.get().consulta == nueva


def test_publish_sin_consulta_que_coincida_queda_sin_ligar():
    Consulta.objects.create(nombre="Otra", contacto="1")
    DbWorkPlanWriter().publish("Plan", "x", propiedades={"Nombre": "Ana"})
    DbWorkPlanWriter().publish("Plan 2", "x")
    assert set(PlanTrabajo.objects.values_list("consulta", flat=True)) == {None}


def test_publish_titulo_vacio():
    with pytest.raises(ValueError):
        DbWorkPlanWriter().publish("  ", "x")


def test_panel_url_usa_panel_base_url(settings):
    settings.PANEL_BASE_URL = "http://localhost:8000"
    assert adapters.panel_url("/panel/ideas/") == "http://localhost:8000/panel/ideas/"


def test_today_items_sin_now_usa_el_reloj_real():
    from freezegun import freeze_time

    Tarea.objects.create(titulo="Facturar", fecha=date(2026, 10, 1))
    with freeze_time("2026-10-01 15:00:00+00:00"):
        assert [i.titulo for i in DbPersonalContext(notion=FakePersonalContext()).today_items()] == ["Facturar"]
