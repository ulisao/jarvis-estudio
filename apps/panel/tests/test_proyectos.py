import pytest
from django.urls import reverse

from apps.estudio.models import Movimiento, Proyecto

pytestmark = pytest.mark.django_db
HX = {"HTTP_HX_REQUEST": "true"}


def test_tablero_por_estado(staff_client):
    Proyecto.objects.create(nombre="Web Sol", estado="activo", proximo_paso="Pasar presupuesto")
    Proyecto.objects.create(nombre="Bot", estado="idea")
    r = staff_client.get(reverse("panel:proyectos"))
    cols = {c["estado"]: c for c in r.context["columnas"]}
    assert [p.nombre for p in cols["activo"]["proyectos"]] == ["Web Sol"]
    assert cols["hecho"]["total"] == 0 and list(cols) == ["idea", "activo", "pausado", "hecho"]
    assert "Pasar presupuesto" in r.content.decode()


def test_crear_proyecto_htmx(staff_client):
    r = staff_client.post(reverse("panel:proyecto_crear"), {"nombre": "Nuevo", "estado": "activo", "area": "web"}, **HX)
    p = Proyecto.objects.get()
    assert (p.nombre, p.estado, p.area) == ("Nuevo", "activo", "web") and "Nuevo" in r.content.decode()
    r = staff_client.post(reverse("panel:proyecto_crear"), {"nombre": "", "estado": "activo"}, **HX)
    assert Proyecto.objects.count() == 1 and "obligatorio" in r.content.decode().lower()


def test_cambiar_estado_desde_el_tablero(staff_client):
    p = Proyecto.objects.create(nombre="X")
    staff_client.post(reverse("panel:proyecto_estado", args=[p.pk]), {"estado": "pausado"}, **HX)
    p.refresh_from_db()
    assert p.estado == "pausado"
    assert staff_client.post(reverse("panel:proyecto_estado", args=[p.pk]), {"estado": "zzz"}, **HX).status_code == 400


def test_detalle_muestra_proximo_paso_y_movimientos(staff_client):
    p = Proyecto.objects.create(nombre="Web Sol", proximo_paso="Llamar a Ana")
    Movimiento.objects.create(concepto="Seña", tipo="ingreso", monto="100000", fecha="2026-10-01", proyecto=p)
    Movimiento.objects.create(concepto="Ajeno", tipo="gasto", monto="5", fecha="2026-10-01")
    html = staff_client.get(reverse("panel:proyecto_detalle", args=[p.pk])).content.decode()
    assert "Llamar a Ana" in html and "Seña" in html and "Ajeno" not in html


def test_editar_detalle_y_borrar(staff_client):
    p = Proyecto.objects.create(nombre="X")
    url = reverse("panel:proyecto_detalle", args=[p.pk])
    r = staff_client.post(url, {"nombre": "Y", "estado": "activo", "area": "", "proximo_paso": "Hacer algo", "notas": ""})
    p.refresh_from_db()
    assert r.status_code == 302 and (p.nombre, p.proximo_paso) == ("Y", "Hacer algo")
    assert "obligatorio" in staff_client.post(url, {"nombre": "", "estado": "idea"}).content.decode().lower()
    r = staff_client.post(reverse("panel:proyecto_borrar", args=[p.pk]), **HX)
    assert not Proyecto.objects.exists() and r["HX-Redirect"] == reverse("panel:proyectos")
