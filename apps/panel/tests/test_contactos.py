import pytest
from django.urls import reverse

from apps.consultas.models import Consulta
from apps.estudio.models import Contacto
from apps.leads.models import Lead

pytestmark = pytest.mark.django_db
HX = {"HTTP_HX_REQUEST": "true"}


def test_lista_y_busqueda(staff_client):
    Contacto.objects.create(nombre="Ana Pérez", relacion="cliente")
    Contacto.objects.create(nombre="Beto", relacion="amigo")
    url = reverse("panel:contactos")
    html = staff_client.get(url).content.decode()
    assert "Ana Pérez" in html and "Beto" in html
    r = staff_client.get(url, {"q": "ana"})
    assert [c.nombre for c in r.context["contactos"]] == ["Ana Pérez"]


def test_crear_htmx(staff_client):
    r = staff_client.post(reverse("panel:contacto_crear"), {"nombre": "Carla", "relacion": "proveedora", "telefono": "351"}, **HX)
    assert Contacto.objects.get().nombre == "Carla" and "Carla" in r.content.decode()
    r = staff_client.post(reverse("panel:contacto_crear"), {"nombre": ""}, **HX)
    assert Contacto.objects.count() == 1 and "obligatorio" in r.content.decode().lower()


def test_detalle_enlaza_lead_y_consulta(staff_client):
    lead = Lead.objects.create(nombre="Panadería Sol")
    cons = Consulta.objects.create(nombre="Ana", negocio="Sol", necesidad="web", detalle="x", contacto="1")
    c = Contacto.objects.create(nombre="Ana", lead=lead, consulta=cons)
    html = staff_client.get(reverse("panel:contacto_detalle", args=[c.pk])).content.decode()
    assert reverse("panel:lead_detalle", args=[lead.pk]) in html
    assert reverse("panel:consulta_detalle", args=[cons.pk]) in html


def test_editar_liga_lead_con_select(staff_client):
    lead = Lead.objects.create(nombre="Panadería Sol")
    c = Contacto.objects.create(nombre="Ana")
    url = reverse("panel:contacto_detalle", args=[c.pk])
    r = staff_client.post(url, {"nombre": "Ana P", "lead": lead.pk, "consulta": "", "cumpleanos": "1990-05-04"})
    c.refresh_from_db()
    assert r.status_code == 302 and c.lead == lead and c.nombre == "Ana P" and str(c.cumpleanos) == "1990-05-04"


def test_borrar(staff_client):
    c = Contacto.objects.create(nombre="Ana")
    r = staff_client.post(reverse("panel:contacto_borrar", args=[c.pk]), **HX)
    assert not Contacto.objects.exists() and r["HX-Redirect"] == reverse("panel:contactos")
