"""Bandeja de aprobación del inicio: cada pendiente trae su botón y se resuelve sin salir del inicio."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.estudio.models import Cobro, PiezaContenido, Proyecto, Seguimiento, Tarea
from apps.leads.models import Lead
from apps.marketing.models import GuionReel, RenderPieza

pytestmark = pytest.mark.django_db
URL = "panel:bandeja_accion"


def _post(client, accion, pk, **extra):
    return client.post(reverse(URL), {"accion": accion, "pk": pk, **extra})


def _items(client):
    return client.get(reverse("panel:inicio")).context["bandeja"]


def _render(fecha=None):
    pieza = PiezaContenido.objects.create(idea="Antes y después", formato="carrusel",
                                          fecha=fecha or timezone.localdate() + timedelta(days=5))
    return RenderPieza.objects.create(pieza=pieza, version=1, estado=RenderPieza.Estado.LISTO,
                                      archivos=["marketing/1/v1/slide-1.png", "marketing/1/v1/guion.json"])


def test_render_listo_aparece_con_miniatura_y_botones(staff_client):
    r = _render()
    item = next(i for i in _items(staff_client) if i["texto"].startswith("Aprobar:"))
    assert [a["accion"] for a in item["acciones"]] == ["render_aprobar", "render_rechazar"]
    assert len(item["miniaturas"]) == 1 and "slide-1.png" in item["miniaturas"][0]
    html = staff_client.get(reverse("panel:inicio")).content.decode()
    assert "Aprobar" in html and 'name="motivo"' in html and str(r.pk) in html


def test_lo_del_dia_a_aprobar_va_agrupado_a_su_pantalla(staff_client):
    from apps.panel.views_aprobar import dia_a_aprobar

    _render(dia_a_aprobar())
    textos = [i["texto"] for i in _items(staff_client)]
    assert any(t.startswith("Aprobar lo que sale") and t.endswith("(1)") for t in textos)
    assert not any(t.startswith("Aprobar: ") for t in textos)


def test_aprobar_render_desde_la_bandeja(staff_client):
    r = _render()
    resp = _post(staff_client, "render_aprobar", r.pk)
    assert resp.status_code == 302 and resp["Location"] == reverse("panel:inicio")
    r.refresh_from_db()
    assert r.estado == RenderPieza.Estado.APROBADO


def test_rechazar_sin_motivo_avisa_y_no_cambia(staff_client):
    r = _render()
    resp = _post(staff_client, "render_rechazar", r.pk)
    r.refresh_from_db()
    assert r.estado == RenderPieza.Estado.LISTO
    html = staff_client.get(resp["Location"]).content.decode()
    assert "motivo" in html


def test_rechazar_con_motivo(staff_client):
    r = _render()
    _post(staff_client, "render_rechazar", r.pk, motivo="más contraste")
    r.refresh_from_db()
    assert r.estado == RenderPieza.Estado.RECHAZADO and r.motivo_rechazo == "más contraste"


def test_guion_tarea_y_cobro(staff_client):
    hoy = timezone.localdate()
    g = GuionReel.objects.create(semana=hoy - timedelta(days=hoy.weekday()), numero=1, titulo="G", guion="g")
    t = Tarea.objects.create(titulo="Llamar al contador", fecha=hoy - timedelta(days=2))
    p = Proyecto.objects.create(nombre="Web Pinturería")
    c = Cobro.objects.create(proyecto=p, descripcion="Anticipo", monto=Decimal("100000"), vencimiento=hoy - timedelta(days=1))
    acciones = {a["accion"] for i in _items(staff_client) for a in i["acciones"]}
    assert {"guion_grabado", "tarea_hecha", "cobro_cobrado"} <= acciones
    _post(staff_client, "guion_grabado", g.pk)
    _post(staff_client, "tarea_hecha", t.pk)
    _post(staff_client, "cobro_cobrado", c.pk)
    g.refresh_from_db(); t.refresh_from_db(); c.refresh_from_db()
    assert g.grabado and t.estado == Tarea.Estado.HECHA and c.estado == Cobro.Estado.COBRADO
    assert not [i for i in _items(staff_client) if i["acciones"]]


def test_seguimiento_muestra_borrador_y_link_de_whatsapp(staff_client):
    lead = Lead.objects.create(nombre="Panadería Sol", telefono="3472 123456", status="contactado")
    s = Seguimiento.objects.create(tipo="lead", objeto_id=lead.pk, texto="Hola! ¿Pudiste ver la propuesta?")
    item = next(i for i in _items(staff_client) if i["texto"] == "Seguimiento a Panadería Sol")
    assert item["links"][0]["href"].startswith("https://wa.me/549")
    html = staff_client.get(reverse("panel:inicio")).content.decode()
    assert "Pudiste ver la propuesta" in html and "Abrir en WhatsApp" in html
    _post(staff_client, "seguimiento_listo", s.pk)
    assert not [i for i in _items(staff_client) if i["texto"].startswith("Seguimiento")]


def test_accion_invalida_y_requiere_staff(staff_client, client):
    assert _post(staff_client, "borrar_todo", 1).status_code == 400
    assert _post(staff_client, "tarea_hecha", "x").status_code == 400
    assert staff_client.get(reverse(URL)).status_code == 405
    client.logout()
    assert _post(client, "tarea_hecha", 1).status_code == 302


def test_demo_por_armar_lleva_al_brief_y_se_marca(staff_client):
    a = Lead.objects.create(nombre="Tienda A", status="sugerido", score=90, dossier={"resumen": "x", "necesidad": "ecommerce"})
    b = Lead.objects.create(nombre="Gym B", status="contactar", score=80, dossier={"resumen": "y", "necesidad": "bot_whatsapp"})
    Lead.objects.create(nombre="Nada C", status="sugerido", score=85, dossier={"resumen": "z", "necesidad": "ninguno"})
    Lead.objects.create(nombre="Error D", status="sugerido", score=85, dossier={"error": "falló"})
    items = [i for i in _items(staff_client) if i["texto"].startswith("Diseñar la demo")]
    assert [i["texto"] for i in items] == ["Diseñar la demo de Tienda A", "Diseñar la demo de Gym B"]
    assert items[0]["url"].endswith("#brief") and "tienda online" in items[0]["detalle"]
    _post(staff_client, "demo_hecha", a.pk)
    _post(staff_client, "demo_no_va", b.pk)
    a.refresh_from_db(); b.refresh_from_db()
    assert a.demo["estado"] == "hecha" and b.demo["estado"] == "no_va"
    assert not [i for i in _items(staff_client) if i["texto"].startswith("Diseñar la demo")]
