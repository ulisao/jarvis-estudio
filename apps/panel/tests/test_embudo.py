from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse
from freezegun import freeze_time

from apps.consultas.models import Consulta
from apps.estudio.models import Contacto, Movimiento, Proyecto
from apps.leads.models import Lead

pytestmark = pytest.mark.django_db


@freeze_time("2026-11-10 15:00")
def test_embudo_muestra_etapas_conversion_y_resalta_la_mayor_caida(staff_client):
    for i in range(4):
        Lead.objects.create(nombre=f"L{i}", status="nuevo")
    c = Consulta.objects.create(nombre="C", contacto="x")
    cli = Contacto.objects.create(nombre="Cli", consulta=c)
    pro = Proyecto.objects.create(nombre="P", cliente=cli)
    Movimiento.objects.create(concepto="p", tipo="ingreso", monto=Decimal(1), fecha=date(2026, 11, 1), proyecto=pro)
    r = staff_client.get(reverse("panel:embudo"))
    html = r.content.decode()
    assert r.status_code == 200
    for texto in ("Leads", "Consultas", "Proyectos", "Cobrado", "25%", "100%", "mayor caída"):
        assert texto in html
    assert 'class="funnel__step is-drop"' in html


def test_embudo_acepta_periodos_y_cae_a_30_si_es_invalido(staff_client):
    for p in ("30", "90", "365"):
        assert f'value="{p}" selected' in staff_client.get(reverse("panel:embudo"), {"dias": p}).content.decode()
    assert 'value="30" selected' in staff_client.get(reverse("panel:embudo"), {"dias": "x"}).content.decode()


def test_embudo_requiere_staff(client):
    assert client.get(reverse("panel:embudo")).status_code == 302
