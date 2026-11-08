"""T5/S4: embudo leads → consultas → proyectos → cobrado."""

from datetime import date, datetime, timezone as tz
from decimal import Decimal

import pytest
from freezegun import freeze_time

from apps.consultas.models import Consulta
from apps.estudio import embudo
from apps.estudio.models import Contacto, Movimiento, Presupuesto, Proyecto
from apps.leads.models import Lead

pytestmark = pytest.mark.django_db

AHORA = datetime(2026, 11, 10, 15, 0, tzinfo=tz.utc)


@pytest.fixture
def fixture_embudo():
    with freeze_time("2026-10-20"):  # dentro de 30 días
        for i in range(10):
            Lead.objects.create(nombre=f"L{i}", status="nuevo")
        consultas = [Consulta.objects.create(nombre=f"C{i}", contacto="x") for i in range(4)]
        lead_cli = Lead.objects.get(nombre="L0")
    with freeze_time("2026-03-01"):  # fuera de 30/90 días, dentro de 365
        Lead.objects.create(nombre="vieja", status="nuevo")
        Consulta.objects.create(nombre="vieja", contacto="x")
    a = Contacto.objects.create(nombre="A", consulta=consultas[0])
    b = Contacto.objects.create(nombre="B", lead=lead_cli)
    pa = Proyecto.objects.create(nombre="PA", cliente=a)
    Proyecto.objects.create(nombre="PB", cliente=b)
    Proyecto.objects.create(nombre="sin cliente")  # no cuenta: no hay cliente
    with freeze_time("2026-10-21"):  # presupuestos creados en el período (T6)
        for _ in range(3):
            Presupuesto.objects.create(fecha=date(2026, 10, 21))
    with freeze_time("2026-03-02"):
        Presupuesto.objects.create(fecha=date(2026, 3, 2))
    Movimiento.objects.create(concepto="pago", tipo="ingreso", monto=Decimal("10"), fecha=date(2026, 11, 1), proyecto=pa)
    Movimiento.objects.create(concepto="gasto", tipo="gasto", monto=Decimal("5"), fecha=date(2026, 11, 1), proyecto=pa)


def por_clave(res):
    return {e["clave"]: e for e in res["etapas"]}


def test_conteos_conversion_y_mayor_caida(fixture_embudo):
    res = embudo.embudo(30, AHORA)
    e = por_clave(res)
    assert [x["clave"] for x in res["etapas"]] == ["leads", "consultas", "presupuestos", "proyectos", "cobrado"]
    assert [x["total"] for x in res["etapas"]] == [10, 4, 3, 2, 1]
    assert [x["conversion"] for x in res["etapas"]] == [None, 40, 75, 67, 50]
    assert res["mayor_caida"] == "consultas"
    assert e["consultas"]["mayor_caida"] is True and e["proyectos"]["mayor_caida"] is False


def test_periodo_mas_largo_suma_lo_viejo(fixture_embudo):
    assert [x["total"] for x in embudo.embudo(365, AHORA)["etapas"]] == [11, 5, 4, 2, 1]


def test_sin_datos_no_rompe_ni_marca_caida():
    res = embudo.embudo(30, AHORA)
    assert [x["total"] for x in res["etapas"]] == [0, 0, 0, 0, 0]
    assert all(x["conversion"] is None for x in res["etapas"]) and res["mayor_caida"] is None


def test_periodo_invalido_cae_a_30():
    assert embudo.embudo(7, AHORA)["dias"] == 30
