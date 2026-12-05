"""T6/S5: presupuestos, cobros y horas en el panel."""

from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse
from freezegun import freeze_time

from apps.archivos import servicios
from apps.consultas.models import Consulta
from apps.estudio.models import Cobro, Contacto, Movimiento, PlanTrabajo, Presupuesto, PresupuestoItem, Proyecto, RegistroHoras

pytestmark = pytest.mark.django_db

PLAN = "## Etapas\n\n### Etapa 1 — Home\n\n- **Estimación:** 4–6 h\n"


@pytest.fixture
def proyecto():
    return Proyecto.objects.create(nombre="Web Sol", cliente=Contacto.objects.create(nombre="Ana"))


@pytest.fixture
def presu():
    p = Presupuesto.objects.create(fecha=date(2026, 3, 1), cliente=Contacto.objects.create(nombre="Ana Pérez"))
    PresupuestoItem.objects.create(presupuesto=p, descripcion="Web", cantidad=1, precio_unitario=Decimal("1000"))
    return p


def test_rutas_exigen_staff(client, user_client, presu, proyecto):
    for url in (reverse("panel:presupuestos"), reverse("panel:presupuesto_detalle", args=[presu.pk]),
                reverse("panel:presupuesto_pdf", args=[presu.pk]), reverse("panel:cobros")):
        assert client.get(url).status_code == 302
        assert user_client.get(url).status_code == 302


def test_lista_y_ficha_de_presupuesto(staff_client, presu):
    r = staff_client.get(reverse("panel:presupuestos"))
    assert r.status_code == 200 and "2026-001" in r.content.decode()
    r = staff_client.get(reverse("panel:presupuesto_detalle", args=[presu.pk]))
    assert r.status_code == 200 and "Ana Pérez" in r.content.decode()


def test_crear_presupuesto_desde_la_consulta(staff_client):
    c = Consulta.objects.create(nombre="Ana", contacto="x")
    PlanTrabajo.objects.create(titulo="Plan", markdown=PLAN, consulta=c)
    r = staff_client.post(reverse("panel:presupuesto_desde_consulta", args=[c.pk]))
    p = Presupuesto.objects.get()
    assert r.status_code == 302 and r.url == reverse("panel:presupuesto_detalle", args=[p.pk])
    assert p.consulta == c and p.items.get().descripcion == "Etapa 1 — Home (4–6 h)"
    assert staff_client.get(reverse("panel:presupuesto_desde_consulta", args=[c.pk])).status_code == 405
    assert Presupuesto.objects.count() == 1


def test_editar_items_y_estado(staff_client, presu):
    staff_client.post(reverse("panel:presupuesto_item_nuevo", args=[presu.pk]),
                      {"descripcion": "Hosting", "cantidad": "2", "precio_unitario": "50"})
    assert presu.total == Decimal("1100")
    r = staff_client.post(reverse("panel:presupuesto_item_nuevo", args=[presu.pk]),
                          {"descripcion": "", "cantidad": "x", "precio_unitario": "1"})
    assert presu.items.count() == 2  # inválido: no se agrega
    item = presu.items.get(descripcion="Hosting")
    staff_client.post(reverse("panel:presupuesto_item_borrar", args=[presu.pk, item.pk]))
    assert presu.items.count() == 1
    staff_client.post(reverse("panel:presupuesto_estado", args=[presu.pk]), {"estado": "enviado"})
    presu.refresh_from_db()
    assert presu.estado == "enviado"
    assert staff_client.post(reverse("panel:presupuesto_estado", args=[presu.pk]), {"estado": "zzz"}).status_code == 400


def test_descarga_pdf(staff_client, presu):
    r = staff_client.get(reverse("panel:presupuesto_pdf", args=[presu.pk]))
    assert r.status_code == 200 and r["Content-Type"] == "application/pdf"
    assert "presupuesto-2026-001.pdf" in r["Content-Disposition"] and r.content.startswith(b"%PDF")


def test_guardar_pdf_en_consulta_o_proyecto(staff_client, presu, proyecto, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    c = Consulta.objects.create(nombre="Ana", contacto="x")
    presu.consulta, presu.proyecto = c, proyecto
    presu.save()
    url = reverse("panel:presupuesto_guardar_pdf", args=[presu.pk])
    assert staff_client.post(url, {"destino": "consulta"}).status_code == 302
    assert staff_client.post(url, {"destino": "proyecto"}).status_code == 302
    assert servicios.adjuntos_de(c).count() == 1 and servicios.adjuntos_de(proyecto).count() == 1
    assert staff_client.post(url, {"destino": "otro"}).status_code == 400


def test_aceptar_crea_proyecto_y_cobros(staff_client, presu):
    r = staff_client.post(reverse("panel:presupuesto_aceptar", args=[presu.pk]), {"crear_proyecto": "1"})
    presu.refresh_from_db()
    assert r.status_code == 302 and presu.estado == "aceptado" and presu.proyecto is not None
    assert Cobro.objects.filter(proyecto=presu.proyecto).count() == 2


def test_aceptar_sin_crear_proyecto(staff_client, presu):
    staff_client.post(reverse("panel:presupuesto_aceptar", args=[presu.pk]))
    presu.refresh_from_db()
    assert presu.estado == "aceptado" and presu.proyecto is None and Proyecto.objects.count() == 0


@freeze_time("2026-11-10 12:00")
def test_lista_de_cobros_con_filtros(staff_client, proyecto):
    Cobro.objects.create(proyecto=proyecto, descripcion="Vencido X", monto=1, vencimiento=date(2026, 11, 1))
    Cobro.objects.create(proyecto=proyecto, descripcion="Futuro X", monto=1, vencimiento=date(2026, 12, 1))
    Cobro.objects.create(proyecto=proyecto, descripcion="Pagado X", monto=1, vencimiento=date(2026, 11, 1)).marcar_cobrado()

    def ver(f):
        return staff_client.get(reverse("panel:cobros"), {"f": f}).content.decode()

    assert "Vencido X" in ver("vencidos") and "Futuro X" not in ver("vencidos") and "Pagado X" not in ver("vencidos")
    pend = ver("pendientes")
    assert "Vencido X" in pend and "Futuro X" in pend and "Pagado X" not in pend
    assert "Pagado X" in ver("cobrados") and "Futuro X" not in ver("cobrados")


def test_marcar_cobrado_desde_el_panel_no_duplica(staff_client, proyecto):
    c = Cobro.objects.create(proyecto=proyecto, descripcion="A", monto=10, vencimiento=date(2026, 11, 1))
    url = reverse("panel:cobro_cobrado", args=[c.pk])
    staff_client.post(url)
    staff_client.post(url)
    assert Movimiento.objects.filter(tipo="ingreso", proyecto=proyecto).count() == 1


def test_alta_de_cobro_en_la_ficha_del_proyecto(staff_client, proyecto):
    url = reverse("panel:proyecto_cobro_nuevo", args=[proyecto.pk])
    staff_client.post(url, {"descripcion": "Extra", "monto": "500", "moneda": "USD", "vencimiento": "2026-12-01"})
    assert Cobro.objects.get().moneda == "USD"
    staff_client.post(url, {"descripcion": "", "monto": "-1", "moneda": "ARS", "vencimiento": "x"})
    assert Cobro.objects.count() == 1


def test_horas_desde_la_ficha_y_rendimiento_visible(staff_client, proyecto):
    url = reverse("panel:proyecto_horas", args=[proyecto.pk])
    staff_client.post(url, {"fecha": "2026-11-01", "horas": "4", "nota": "home"})
    staff_client.post(url, {"fecha": "2026-11-01", "horas": "0", "nota": ""})
    staff_client.post(url, {"fecha": "2026-11-01", "horas": "x", "nota": ""})
    assert RegistroHoras.objects.count() == 1
    Cobro.objects.create(proyecto=proyecto, descripcion="A", monto=2000, vencimiento=date(2026, 11, 1)).marcar_cobrado()
    html = staff_client.get(reverse("panel:proyecto_detalle", args=[proyecto.pk])).content.decode()
    assert "$/hora" in html and "500" in html and "home" in html


def test_ranking_en_el_embudo(staff_client, proyecto):
    RegistroHoras.objects.create(proyecto=proyecto, fecha=date(2026, 11, 1), horas=2)
    Cobro.objects.create(proyecto=proyecto, descripcion="A", monto=2000, vencimiento=date(2026, 11, 1)).marcar_cobrado()
    html = staff_client.get(reverse("panel:embudo")).content.decode()
    assert "Qué rinde" in html and "Web Sol" in html and "Presupuestos" in html
