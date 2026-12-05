from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.estudio.models import Contacto, Movimiento, Proyecto

pytestmark = pytest.mark.django_db


def test_ficha_de_contacto_muestra_proyectos_y_total_cobrado_por_moneda(staff_client):
    cli = Contacto.objects.create(nombre="Cliente Uno")
    pro = Proyecto.objects.create(nombre="Web Uno", cliente=cli)
    Movimiento.objects.create(concepto="a", tipo="ingreso", monto=Decimal("1500"), moneda="ARS", fecha=date(2026, 11, 1), proyecto=pro)
    Movimiento.objects.create(concepto="b", tipo="ingreso", monto=Decimal("100"), moneda="USD", fecha=date(2026, 11, 2), cliente=cli)
    Movimiento.objects.create(concepto="g", tipo="gasto", monto=Decimal("999"), moneda="ARS", fecha=date(2026, 11, 2), proyecto=pro)
    html = staff_client.get(reverse("panel:contacto_detalle", args=[cli.pk])).content.decode()
    assert "Web Uno" in html and f'href="{reverse("panel:proyecto_detalle", args=[pro.pk])}"' in html
    assert "Cobrado" in html and 'data-total="ARS:1500"' in html and 'data-total="USD:100"' in html


def test_proyecto_se_edita_con_cliente_y_la_ficha_lo_enlaza(staff_client):
    cli = Contacto.objects.create(nombre="Cliente Dos")
    pro = Proyecto.objects.create(nombre="App")
    r = staff_client.post(reverse("panel:proyecto_detalle", args=[pro.pk]),
                          {"nombre": "App", "area": "", "estado": "idea", "proximo_paso": "", "notas": "", "cliente": cli.pk})
    assert r.status_code == 302
    pro.refresh_from_db()
    assert pro.cliente == cli
    html = staff_client.get(reverse("panel:proyecto_detalle", args=[pro.pk])).content.decode()
    assert f'href="{reverse("panel:contacto_detalle", args=[cli.pk])}"' in html


def test_finanzas_filtra_por_cliente(staff_client):
    a, b = Contacto.objects.create(nombre="A"), Contacto.objects.create(nombre="B")
    Movimiento.objects.create(concepto="pago-de-A", tipo="ingreso", monto=1, fecha=date(2026, 11, 1), cliente=a)
    Movimiento.objects.create(concepto="pago-de-B", tipo="ingreso", monto=1, fecha=date(2026, 11, 1), cliente=b)
    html = staff_client.get(reverse("panel:finanzas"), {"mes": "2026-11", "cliente": a.pk}).content.decode()
    assert "pago-de-A" in html and "pago-de-B" not in html
    todo = staff_client.get(reverse("panel:finanzas"), {"mes": "2026-11"}).content.decode()
    assert "pago-de-A" in todo and "pago-de-B" in todo


def test_movimiento_editar_permite_elegir_cliente(staff_client):
    cli = Contacto.objects.create(nombre="A")
    m = Movimiento.objects.create(concepto="x", tipo="ingreso", monto=1, fecha=date(2026, 11, 1))
    r = staff_client.post(reverse("panel:movimiento_editar", args=[m.pk]),
                          {"concepto": "x", "tipo": "ingreso", "monto": "1", "moneda": "ARS", "categoria": "",
                           "fecha": "2026-11-01", "proyecto": "", "cliente": cli.pk, "notas": ""})
    assert r.status_code in (200, 302)
    m.refresh_from_db()
    assert m.cliente == cli
