"""T6/S5: presupuestos (numeración, totales, desde plan), aceptación y PDF."""

from datetime import date
from decimal import Decimal

import pytest
from freezegun import freeze_time

from apps.archivos import servicios
from apps.consultas.models import Consulta
from apps.estudio import negocio
from apps.estudio.models import Cobro, Contacto, PlanTrabajo, Presupuesto, PresupuestoItem, Proyecto
from apps.estudio.pdf import datos_documento, generar_pdf

pytestmark = pytest.mark.django_db

PLAN = """# Plan — Panadería Sol — Sitio web

## Diagnóstico

Algo.

## Etapas

### Etapa 1 — Diseño y estructura

- **Objetivo:** definir.
- **Estimación:** 6–10 h

### Etapa 2 — Desarrollo

- **Estimación:** 12–16 h

## Prompts para Claude Code

### Etapa 1 — Diseño y estructura

```text
no debe contar
```
"""


def presupuesto(**kw):
    kw.setdefault("fecha", date(2026, 3, 1))
    return Presupuesto.objects.create(**kw)


def test_numero_correlativo_por_anio():
    a, b = presupuesto(), presupuesto()
    c = presupuesto(fecha=date(2027, 1, 5))
    d = presupuesto(fecha=date(2026, 12, 31))
    assert [x.numero for x in (a, b, c, d)] == ["2026-001", "2026-002", "2027-001", "2026-003"]


def test_numero_no_se_reasigna_al_guardar_de_nuevo():
    a = presupuesto()
    a.notas = "x"
    a.save()
    assert a.numero == "2026-001" and Presupuesto.objects.count() == 1


def test_totales_y_vigencia():
    p = presupuesto(validez_dias=15)
    PresupuestoItem.objects.create(presupuesto=p, descripcion="Web", cantidad=Decimal("1"), precio_unitario=Decimal("250000"))
    PresupuestoItem.objects.create(presupuesto=p, descripcion="Horas", cantidad=Decimal("2.5"), precio_unitario=Decimal("1000.50"))
    assert p.total == Decimal("252501.25")
    assert p.vigente_hasta == date(2026, 3, 16)
    assert presupuesto().total == Decimal("0")


def test_items_desde_plan_toma_las_etapas_con_su_estimacion():
    items = negocio.items_desde_plan(PLAN)
    assert [i["descripcion"] for i in items] == ["Etapa 1 — Diseño y estructura (6–10 h)", "Etapa 2 — Desarrollo (12–16 h)"]
    assert all(i["cantidad"] == 1 and i["precio_unitario"] == 0 for i in items)


def test_items_desde_plan_sin_etapas_devuelve_vacio():
    assert negocio.items_desde_plan("# Plan\n\n## Diagnóstico\nnada") == []
    assert negocio.items_desde_plan("") == []


def test_crear_desde_consulta_con_plan_y_cliente():
    c = Consulta.objects.create(nombre="Ana", negocio="Panadería Sol", contacto="ana@x.com", necesidad="web")
    PlanTrabajo.objects.create(titulo="Plan", markdown=PLAN, consulta=c)
    cli = Contacto.objects.create(nombre="Ana", consulta=c)
    p = negocio.crear_presupuesto_desde_consulta(c)
    assert p.consulta == c and p.cliente == cli and p.estado == "borrador"
    assert p.items.count() == 2 and p.total == 0


def test_crear_desde_consulta_sin_plan_deja_un_item_para_completar():
    c = Consulta.objects.create(nombre="Ana", contacto="x", necesidad="bot")
    p = negocio.crear_presupuesto_desde_consulta(c)
    assert p.items.count() == 1 and p.items.get().precio_unitario == 0
    assert "Bot de WhatsApp" in p.items.get().descripcion


def test_plan_guardado_en_la_consulta_tambien_sirve():
    c = Consulta.objects.create(nombre="Ana", contacto="x", plan_markdown=PLAN)
    assert negocio.crear_presupuesto_desde_consulta(c).items.count() == 2


@freeze_time("2026-11-10 12:00")
def test_aceptar_crea_proyecto_cliente_y_cobros():
    c = Consulta.objects.create(nombre="Ana", negocio="Sol", contacto="+54 9 3472 555555", necesidad="web")
    p = presupuesto(consulta=c, moneda="ARS")
    PresupuestoItem.objects.create(presupuesto=p, descripcion="Web", cantidad=1, precio_unitario=Decimal("300001"))
    proyecto = negocio.aceptar_presupuesto(p)
    p.refresh_from_db()
    assert p.estado == "aceptado" and p.proyecto == proyecto
    assert proyecto.cliente is not None and proyecto.cliente.consulta == c and proyecto.estado == "activo"
    assert p.cliente == proyecto.cliente
    cobros = list(Cobro.objects.filter(proyecto=proyecto).order_by("vencimiento"))
    assert [x.descripcion for x in cobros] == ["Anticipo 50%", "Saldo"]
    assert sum(x.monto for x in cobros) == Decimal("300001.00") and cobros[0].monto == Decimal("150000.50")
    assert cobros[0].vencimiento == date(2026, 11, 10) and cobros[1].vencimiento > cobros[0].vencimiento
    assert all(x.moneda == "ARS" and x.estado == "pendiente" for x in cobros)


def test_aceptar_dos_veces_no_duplica():
    p = presupuesto()
    PresupuestoItem.objects.create(presupuesto=p, descripcion="x", cantidad=1, precio_unitario=100)
    negocio.aceptar_presupuesto(p)
    negocio.aceptar_presupuesto(p)
    assert Proyecto.objects.count() == 1 and Cobro.objects.count() == 2


def test_aceptar_total_cero_crea_proyecto_sin_cobros():
    p = presupuesto()
    negocio.aceptar_presupuesto(p)
    assert Proyecto.objects.count() == 1 and Cobro.objects.count() == 0


def test_aceptar_sin_proyecto_solo_cambia_estado():
    p = presupuesto()
    assert negocio.aceptar_presupuesto(p, crear_proyecto=False) is None
    p.refresh_from_db()
    assert p.estado == "aceptado" and Proyecto.objects.count() == 0


def test_pdf_arranca_con_pdf_y_documento_trae_cliente_y_total(settings):
    cli = Contacto.objects.create(nombre="Ana Pérez")
    p = presupuesto(cliente=cli, moneda="USD", notas="50% de anticipo.")
    PresupuestoItem.objects.create(presupuesto=p, descripcion="Sitio web", cantidad=1, precio_unitario=Decimal("1500"))
    pdf = generar_pdf(p)
    assert pdf.startswith(b"%PDF") and len(pdf) > 5000
    doc = datos_documento(p)
    texto = "\n".join(doc["lineas"])
    assert "2026-001" in texto and "Ana Pérez" in texto and "Sitio web" in texto
    assert "1.500,00" in doc["total"] and "USD" in doc["total"]
    assert "50% de anticipo." in texto and "estudiobaretta.com.ar" in texto and "15 días" in texto


def test_pdf_con_texto_largo_y_sin_items_no_rompe():
    p = presupuesto(notas="x" * 3000)
    for i in range(60):
        PresupuestoItem.objects.create(presupuesto=p, descripcion=f"Ítem {i} " + "larga " * 30, cantidad=1, precio_unitario=1)
    assert generar_pdf(p).startswith(b"%PDF")
    assert generar_pdf(presupuesto()).startswith(b"%PDF")


def test_guardar_pdf_en_consulta_y_proyecto(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    c = Consulta.objects.create(nombre="Ana", contacto="x")
    pr = Proyecto.objects.create(nombre="P")
    p = presupuesto(consulta=c, proyecto=pr)
    a = negocio.guardar_pdf_adjunto(p, c)
    b = negocio.guardar_pdf_adjunto(p, pr)
    assert a.nombre == "presupuesto-2026-001.pdf" and a.tipo == "documento" and a.tamano > 0
    assert servicios.adjuntos_de(c).count() == 1 and servicios.adjuntos_de(pr).count() == 1
    assert b.archivo.read(4) == b"%PDF"


# --- Precios automáticos por horas (2026-12) ---------------------------------------------------


@pytest.mark.parametrize("texto,horas", [("6–10 h", "8"), ("6-10 hs", "8"), ("4 a 6 horas", "5"), ("12 h", "12"),
                                         ("Etapa 1 — Landing (2,5–3,5 h)", "3"), ("sin estimación", None)])
def test_horas_de(texto, horas):
    from apps.estudio.negocio import horas_de

    assert horas_de(texto) == (Decimal(horas) if horas else None)


def test_precio_por_horas_redondea_a_mil():
    from apps.estudio.negocio import precio_por_horas

    assert precio_por_horas(Decimal("3"), Decimal("23333")) == Decimal("70000")
    assert precio_por_horas(None, Decimal("1000")) == 0 and precio_por_horas(Decimal(5), Decimal(0)) == 0


def test_recalcular_reprecia_solo_items_con_horas():
    from apps.estudio import negocio
    from apps.estudio.models import Presupuesto, PresupuestoItem

    p = Presupuesto.objects.create()
    a = PresupuestoItem.objects.create(presupuesto=p, descripcion="Etapa 1 — Web (6–10 h)", cantidad=1, precio_unitario=0)
    b = PresupuestoItem.objects.create(presupuesto=p, descripcion="Dominio", cantidad=1, precio_unitario=Decimal("15000"))
    assert negocio.recalcular(p, Decimal("20000")) == 1
    a.refresh_from_db(); b.refresh_from_db()
    assert a.precio_unitario == Decimal("160000") and b.precio_unitario == Decimal("15000")


def test_panel_recalcular(admin_client):
    from django.urls import reverse

    from apps.estudio.models import Presupuesto, PresupuestoItem

    p = Presupuesto.objects.create()
    PresupuestoItem.objects.create(presupuesto=p, descripcion="Etapa 1 — Web (6–10 h)", cantidad=1, precio_unitario=0)
    html = admin_client.get(reverse("panel:presupuesto_detalle", args=[p.pk])).content.decode()
    assert "Recalcular" in html
    r = admin_client.post(reverse("panel:presupuesto_recalcular", args=[p.pk]), {"precio_hora": "30.000"})
    assert r.status_code == 302 and p.total == Decimal("240000")
    assert admin_client.post(reverse("panel:presupuesto_recalcular", args=[p.pk]), {"precio_hora": "abc"}).status_code == 400
