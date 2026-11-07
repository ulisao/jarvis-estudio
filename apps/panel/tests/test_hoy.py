from datetime import date, datetime, timezone as tz

import pytest
from django.urls import reverse
from freezegun import freeze_time

from apps.consultas.models import Consulta
from apps.estudio.models import PiezaContenido, Tarea
from apps.leads.models import Lead

pytestmark = pytest.mark.django_db


@freeze_time("2026-11-10 15:00")
def test_hoy_renderiza_secciones_y_enlaza_a_las_fichas(staff_client):
    p = PiezaContenido.objects.create(idea="Carrusel precios", estado="programado", fecha=date(2026, 11, 10))
    lead = Lead.objects.create(nombre="Panadería Sol", status="contactar")
    c = Consulta.objects.create(nombre="Ana Pérez", contacto="x", estado="nueva")
    Consulta.objects.filter(pk=c.pk).update(recibida=datetime(2026, 11, 9, 10, 0, tzinfo=tz.utc))
    Tarea.objects.create(titulo="Mandar factura", fecha=date(2026, 11, 9))
    r = staff_client.get(reverse("panel:hoy"))
    html = r.content.decode()
    assert r.status_code == 200
    for texto in ("Qué publicar", "A quién responder", "Qué cobrar", "Carrusel precios", "Panadería Sol", "Ana Pérez",
                  "Mandar factura", "vencida"):
        assert texto in html
    for url in (reverse("panel:pieza_detalle", args=[p.pk]), reverse("panel:lead_detalle", args=[lead.pk]),
                reverse("panel:consulta_detalle", args=[c.pk])):
        assert f'href="{url}"' in html


def test_hoy_requiere_staff(client):
    assert client.get(reverse("panel:hoy")).status_code == 302


def test_el_inicio_incluye_hoy_y_conserva_sus_widgets(staff_client):
    html = staff_client.get(reverse("panel:inicio")).content.decode()
    assert "Qué publicar" in html and "Últimas consultas" in html and "Agenda de hoy" in html
