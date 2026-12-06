from datetime import date, datetime, timezone as tz

import pytest
from django.urls import reverse
from freezegun import freeze_time

from apps.consultas.models import Consulta
from apps.estudio.models import PiezaContenido, Tarea
from apps.leads.models import Lead

pytestmark = pytest.mark.django_db


@freeze_time("2026-11-10 15:00")
def test_hoy_redirige_al_inicio(staff_client):
    """"Hoy" se fusionó con el inicio en 2026-12."""
    assert staff_client.get(reverse("panel:hoy"))["Location"] == reverse("panel:inicio")


def test_hoy_requiere_staff(client):
    assert client.get(reverse("panel:hoy")).status_code == 302


def test_el_inicio_tiene_bandeja_unica_y_las_cuatro_areas(staff_client):
    """Desde la reorganización (2026-12) el inicio muestra una sola bandeja y un resumen por área;
    "Hoy" se fusionó con el inicio."""
    html = staff_client.get(reverse("panel:inicio")).content.decode()
    assert "Para vos, ahora" in html
    for area in ("Ventas", "Marketing", "Día a día", "Plata"):
        assert area in html
