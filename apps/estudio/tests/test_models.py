"""11.E1 — modelos del negocio."""

from datetime import date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from django.db import IntegrityError

from apps.consultas.models import Consulta
from apps.estudio import models as m
from apps.leads.models import Lead

pytestmark = pytest.mark.django_db
CORDOBA = ZoneInfo("America/Argentina/Cordoba")


def test_choices_de_los_enums():
    assert m.Tarea.Estado.values == ["pendiente", "en_curso", "hecha"]
    assert m.Proyecto.Estado.values == ["idea", "activo", "pausado", "hecho"]
    assert m.Movimiento.Tipo.values == ["ingreso", "gasto"]
    assert m.Movimiento.Moneda.values == ["ARS", "USD"]
    assert m.PiezaContenido.Estado.values == ["idea", "borrador", "programado", "publicado"]
    assert m.PiezaContenido.Pilar.values == ["educacion", "demostracion", "persona", "confianza"]
    assert m.PiezaContenido.Formato.values == ["reel", "carrusel", "historia", "post"]
    assert m.PiezaContenido.Semana.values == ["lanzamiento", "s1", "s2", "s3", "s4", "banco"]
    assert m.PiezaContenido.Objetivo.values == ["descubrimiento", "utilidad", "confianza", "negocio"]
    assert m.PlanTrabajo.Estado.values == ["nuevo", "revisado", "enviado", "descartado", "incompleto"]


def test_tarea_defaults_y_str():
    t = m.Tarea.objects.create(titulo="Llamar a Ana")
    assert t.estado == "pendiente" and t.fecha is None and t.hora is None
    assert t.creada and t.actualizada
    assert str(t) == "Llamar a Ana"


def test_tareas_ordenadas_por_fecha_y_hora_con_las_sin_fecha_al_final():
    sin = m.Tarea.objects.create(titulo="sin fecha")
    tarde = m.Tarea.objects.create(titulo="tarde", fecha=date(2026, 10, 1), hora=time(18))
    temprano = m.Tarea.objects.create(titulo="temprano", fecha=date(2026, 10, 1), hora=time(9))
    manana = m.Tarea.objects.create(titulo="mañana", fecha=date(2026, 10, 2))
    assert list(m.Tarea.objects.all()) == [temprano, tarde, manana, sin]


def test_compromiso_y_idea_str():
    c = m.Compromiso.objects.create(titulo="Dentista", inicio=datetime(2026, 10, 1, 15, tzinfo=CORDOBA))
    assert str(c) == "Dentista" and c.todo_el_dia is False
    assert str(m.Idea.objects.create(titulo="Una idea")) == "Una idea"


def test_proyecto_contacto_str_y_defaults():
    p = m.Proyecto.objects.create(nombre="Jarvis")
    assert p.estado == "idea" and str(p) == "Jarvis"
    assert str(m.Contacto.objects.create(nombre="Ana")) == "Ana"


def test_contacto_ligado_a_lead_y_consulta():
    lead = Lead.objects.create(place_id="p1", nombre="Panadería Sol")
    consulta = Consulta.objects.create(nombre="Ana", contacto="123")
    c = m.Contacto.objects.create(nombre="Ana", lead=lead, consulta=consulta)
    lead.delete()
    c.refresh_from_db()
    assert c.lead is None and c.consulta == consulta  # SET_NULL: el contacto sobrevive


def test_movimiento_decimal_y_moneda_por_defecto():
    mov = m.Movimiento.objects.create(
        concepto="Web Sol", tipo="ingreso", monto=Decimal("150000.50"), fecha=date(2026, 10, 1)
    )
    mov.refresh_from_db()
    assert mov.moneda == "ARS" and mov.monto == Decimal("150000.50")
    assert str(mov) == "Web Sol (ingreso 150000.50 ARS)"


def test_movimiento_ligado_a_proyecto_con_set_null():
    proyecto = m.Proyecto.objects.create(nombre="Jarvis")
    mov = m.Movimiento.objects.create(
        concepto="API", tipo="gasto", monto=Decimal("10"), fecha=date(2026, 10, 1), proyecto=proyecto
    )
    proyecto.delete()
    mov.refresh_from_db()
    assert mov.proyecto is None


def test_pieza_contenido_defaults_y_str():
    p = m.PiezaContenido.objects.create(idea="Reel de la demo")
    assert (p.estado, p.es_demo, p.fecha) == ("idea", False, None)
    assert str(p) == "Reel de la demo"


def test_plan_trabajo_defaults_y_str():
    p = m.PlanTrabajo.objects.create(titulo="Plan — Sol", markdown="# Plan")
    assert p.estado == "nuevo" and p.propiedades == {} and p.consulta is None
    assert str(p) == "Plan — Sol"


@pytest.mark.parametrize(
    "modelo,campos",
    [
        (m.Tarea, {"titulo": "t"}),
        (m.Compromiso, {"titulo": "c", "inicio": datetime(2026, 10, 1, 9, tzinfo=CORDOBA)}),
        (m.Idea, {"titulo": "i"}),
        (m.Proyecto, {"nombre": "p"}),
        (m.Contacto, {"nombre": "n"}),
        (m.Movimiento, {"concepto": "m", "tipo": "gasto", "monto": Decimal("1"), "fecha": date(2026, 10, 1)}),
        (m.PiezaContenido, {"idea": "x"}),
        (m.PlanTrabajo, {"titulo": "p", "markdown": ""}),
    ],
)
def test_notion_page_id_unico_pero_repetible_en_null(modelo, campos):
    modelo.objects.create(**campos)
    modelo.objects.create(**campos)  # dos sin id de Notion conviven (NULL)
    modelo.objects.create(**campos, notion_page_id="a" * 32)
    with pytest.raises(IntegrityError):
        modelo.objects.create(**campos, notion_page_id="a" * 32)


def test_pieza_caption_default_vacio(db):
    from apps.estudio.models import PiezaContenido
    assert PiezaContenido.objects.create(idea="x").caption == ""
