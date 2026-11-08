"""T6/S5: cobros (marcar cobrado, vencidos, Hoy) y horas ($/hora)."""

from datetime import date
from decimal import Decimal

import pytest
from freezegun import freeze_time

from apps.estudio import hoy, negocio
from apps.estudio.models import Cobro, Contacto, Movimiento, Proyecto, RegistroHoras

pytestmark = pytest.mark.django_db


@pytest.fixture
def proyecto():
    return Proyecto.objects.create(nombre="Web Sol", cliente=Contacto.objects.create(nombre="Ana"))


def cobro(proyecto, venc="2026-11-10", monto="1000", **kw):
    return Cobro.objects.create(proyecto=proyecto, descripcion="Anticipo 50%", monto=Decimal(monto),
                                vencimiento=date.fromisoformat(venc), **kw)


def test_marcar_cobrado_crea_ingreso_con_cliente_y_proyecto(proyecto):
    c = cobro(proyecto, moneda="USD")
    mov = c.marcar_cobrado(date(2026, 11, 12))
    c.refresh_from_db()
    assert c.estado == "cobrado" and c.cobrado_el == date(2026, 11, 12) and c.movimiento == mov
    assert (mov.tipo, mov.monto, mov.moneda, mov.fecha) == ("ingreso", Decimal("1000"), "USD", date(2026, 11, 12))
    assert mov.proyecto == proyecto and mov.cliente == proyecto.cliente and "Anticipo 50%" in mov.concepto
    assert c.cliente == proyecto.cliente


def test_marcar_cobrado_dos_veces_no_duplica_el_movimiento(proyecto):
    c = cobro(proyecto)
    m1 = c.marcar_cobrado()
    m2 = c.marcar_cobrado()
    assert m1.pk == m2.pk and Movimiento.objects.count() == 1


@freeze_time("2026-11-10 12:00")
def test_vencido_solo_si_pendiente_y_vencimiento_anterior_a_hoy(proyecto):
    ayer, hoy_, manana = cobro(proyecto, "2026-11-09"), cobro(proyecto, "2026-11-10"), cobro(proyecto, "2026-11-11")
    pagado = cobro(proyecto, "2026-11-01")
    pagado.marcar_cobrado()
    assert [c.es_vencido() for c in (ayer, hoy_, manana, pagado)] == [True, False, False, False]
    assert set(Cobro.vencidos()) == {ayer}


@freeze_time("2026-11-10 12:00")
def test_cobros_pendientes_trae_vencidos_hoy_y_proximos_7_dias(proyecto):
    cobro(proyecto, "2026-11-01", "1")  # vencido
    cobro(proyecto, "2026-11-10", "2")  # hoy
    cobro(proyecto, "2026-11-17", "3")  # +7: entra
    cobro(proyecto, "2026-11-18", "4")  # +8: no
    cobro(proyecto, "2026-11-02", "5").marcar_cobrado()  # cobrado: no
    items = hoy.cobros_pendientes()
    assert [i["vencido"] for i in items] == [True, False, False]
    assert len(items) == 3 and "Web Sol" in items[0]["titulo"] and "ARS" in items[0]["detalle"]
    assert items[0]["url"].startswith("/panel/") and hoy.resumen_hoy()["cobrar"] == items


def test_registro_horas_y_rendimiento(proyecto):
    RegistroHoras.objects.create(proyecto=proyecto, fecha=date(2026, 11, 1), horas=Decimal("2.5"))
    RegistroHoras.objects.create(proyecto=proyecto, fecha=date(2026, 11, 2), horas=Decimal("7.5"), nota="demo")
    cobro(proyecto, monto="10000").marcar_cobrado()
    cobro(proyecto, monto="100", moneda="USD").marcar_cobrado()
    r = negocio.resumen_proyecto(proyecto)
    assert r["horas"] == Decimal("10")
    assert r["cobrado"] == {"ARS": Decimal("10000"), "USD": Decimal("100")}
    assert r["por_hora"] == {"ARS": Decimal("1000"), "USD": Decimal("10")}


def test_rendimiento_sin_horas_no_divide_por_cero(proyecto):
    cobro(proyecto, monto="10000").marcar_cobrado()
    r = negocio.resumen_proyecto(proyecto)
    assert r["horas"] == 0 and r["por_hora"] == {"ARS": None, "USD": None}


def test_rendimiento_solo_cuenta_cobrado_no_pendiente(proyecto):
    RegistroHoras.objects.create(proyecto=proyecto, fecha=date(2026, 11, 1), horas=2)
    cobro(proyecto, monto="500")  # pendiente
    assert negocio.resumen_proyecto(proyecto)["por_hora"]["ARS"] == 0


def test_ranking_ordena_por_pesos_por_hora_y_omite_sin_horas(proyecto):
    otro = Proyecto.objects.create(nombre="Bot")
    sin_horas = Proyecto.objects.create(nombre="Sin horas")
    for p, horas, monto in ((proyecto, 10, "5000"), (otro, 2, "4000"), (sin_horas, 0, "9000")):
        if horas:
            RegistroHoras.objects.create(proyecto=p, fecha=date(2026, 11, 1), horas=horas)
        cobro(p, monto=monto).marcar_cobrado()
    rank = negocio.ranking_rendimiento("ARS")
    assert [(r["proyecto"].nombre, r["por_hora"]) for r in rank] == [("Bot", Decimal("2000")), ("Web Sol", Decimal("500"))]
