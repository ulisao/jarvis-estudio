"""Presupuestos (PDF), cobros y horas en el panel (S5). La lógica vive en `apps.estudio.negocio`."""

from __future__ import annotations

from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.archivos.servicios import ArchivoInvalido
from apps.consultas.models import Consulta
from apps.estudio import negocio
from apps.estudio.models import Cobro, Presupuesto, PresupuestoItem, Proyecto, RegistroHoras
from apps.estudio.pdf import generar_pdf

from . import crud
from .forms import CobroForm, HorasForm, PresupuestoForm, PresupuestoItemForm
from .views import render_panel

FILTROS_COBROS = (("pendientes", "Pendientes"), ("vencidos", "Vencidos"), ("cobrados", "Cobrados"))


# --- Presupuestos -----------------------------------------------------------------------


@staff_member_required
def presupuestos(request):
    estado = (request.GET.get("estado") or "").strip()
    qs = Presupuesto.objects.select_related("cliente").prefetch_related("items")
    if estado in Presupuesto.Estado.values:
        qs = qs.filter(estado=estado)
    else:
        estado = ""
    return render_panel(request, "panel/presupuestos.html", "presupuestos", presupuestos=list(qs[:200]),
                        estado=estado, estados=Presupuesto.Estado.choices)


def _ficha(request, p: Presupuesto, *, form=None, item_form=None, error: str = "", status: int = 200):
    consulta_ok = p.consulta_id is not None
    proyecto_ok = p.proyecto_id is not None
    return render_panel(
        request, "panel/presupuesto_detalle.html", "presupuestos", status=status, p=p, items=list(p.items.all()),
        form=form or PresupuestoForm(instance=p), item_form=item_form or PresupuestoItemForm(),
        estados=Presupuesto.Estado.choices, error=error, puede_consulta=consulta_ok, puede_proyecto=proyecto_ok,
        cobros=list(p.cobros.all()),
        precio_hora=negocio.precio_hora_default(),
        con_horas=any(negocio.horas_de(i.descripcion) for i in p.items.all()),
    )


@staff_member_required
@require_POST
def presupuesto_crear(request):
    p = Presupuesto.objects.create()
    return redirect("panel:presupuesto_detalle", pk=p.pk)


@staff_member_required
@require_POST
def presupuesto_desde_consulta(request, pk: int):
    consulta = get_object_or_404(Consulta, pk=pk)
    p = negocio.crear_presupuesto_desde_consulta(consulta)
    return redirect("panel:presupuesto_detalle", pk=p.pk)


@staff_member_required
@require_POST
def presupuesto_recalcular(request, pk: int):
    """Reprecia los ítems con horas ("(6–10 h)") a un precio por hora."""
    from decimal import Decimal, InvalidOperation

    p = get_object_or_404(Presupuesto, pk=pk)
    try:
        precio = Decimal(request.POST.get("precio_hora", "").replace(".", "").replace(",", ".").strip())
    except InvalidOperation:
        return _ficha(request, p, error="Precio por hora inválido.", status=400)
    if precio < 0:
        return _ficha(request, p, error="Precio por hora inválido.", status=400)
    negocio.recalcular(p, precio)
    return redirect("panel:presupuesto_detalle", pk=pk)


@staff_member_required
def presupuesto_detalle(request, pk: int):
    p = get_object_or_404(Presupuesto, pk=pk)
    if request.method == "POST":
        form = PresupuestoForm(request.POST, instance=p)
        if form.is_valid():
            form.save()
            return redirect("panel:presupuesto_detalle", pk=pk)
        return _ficha(request, p, form=form, error=form.resumen_errores(), status=400)
    return _ficha(request, p)


@staff_member_required
@require_POST
def presupuesto_estado(request, pk: int):
    p = get_object_or_404(Presupuesto, pk=pk)
    nuevo = request.POST.get("estado", "")
    if nuevo not in Presupuesto.Estado.values:
        return HttpResponseBadRequest("Estado inválido")
    p.estado = nuevo
    p.save(update_fields=["estado"])
    return redirect("panel:presupuesto_detalle", pk=pk)


@staff_member_required
@require_POST
def presupuesto_item_nuevo(request, pk: int):
    p = get_object_or_404(Presupuesto, pk=pk)
    form = PresupuestoItemForm(request.POST)
    if form.is_valid():
        form.instance.presupuesto = p
        form.save()
        return redirect("panel:presupuesto_detalle", pk=pk)
    return _ficha(request, p, item_form=form, error=form.resumen_errores(), status=400)


@staff_member_required
@require_POST
def presupuesto_item_borrar(request, pk: int, ipk: int):
    get_object_or_404(PresupuestoItem, pk=ipk, presupuesto_id=pk).delete()
    return redirect("panel:presupuesto_detalle", pk=pk)


@staff_member_required
@require_POST
def presupuesto_borrar(request, pk: int):
    return crud.borrar_objeto(request, Presupuesto, pk, reverse("panel:presupuestos"))


@staff_member_required
def presupuesto_pdf(request, pk: int):
    p = get_object_or_404(Presupuesto, pk=pk)
    resp = HttpResponse(generar_pdf(p), content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="presupuesto-{p.numero}.pdf"'
    return resp


@staff_member_required
@require_POST
def presupuesto_guardar_pdf(request, pk: int):
    """Adjunta el PDF a la consulta o al proyecto del presupuesto (`destino=consulta|proyecto`)."""
    p = get_object_or_404(Presupuesto, pk=pk)
    destino = {"consulta": p.consulta, "proyecto": p.proyecto}.get(request.POST.get("destino", ""))
    if destino is None:
        return HttpResponseBadRequest("Destino inválido: el presupuesto no tiene consulta/proyecto para ese destino")
    try:
        negocio.guardar_pdf_adjunto(p, destino)
    except ArchivoInvalido as e:
        return _ficha(request, p, error=str(e), status=400)
    return redirect(reverse("panel:presupuesto_detalle", args=[pk]))


@staff_member_required
@require_POST
def presupuesto_aceptar(request, pk: int):
    p = get_object_or_404(Presupuesto, pk=pk)
    proyecto = negocio.aceptar_presupuesto(p, crear_proyecto=request.POST.get("crear_proyecto") == "1")
    if proyecto is not None:
        return redirect("panel:proyecto_detalle", pk=proyecto.pk)
    return redirect("panel:presupuesto_detalle", pk=pk)


# --- Cobros ------------------------------------------------------------------------------


@staff_member_required
def cobros(request):
    filtro = request.GET.get("f", "pendientes")
    hoy = timezone.localdate()
    qs = Cobro.objects.select_related("proyecto__cliente")
    if filtro == "vencidos":
        qs = Cobro.vencidos(hoy).select_related("proyecto__cliente")
    elif filtro == "cobrados":
        qs = qs.filter(estado=Cobro.Estado.COBRADO).order_by("-cobrado_el", "-id")
    else:
        filtro = "pendientes"
        qs = qs.filter(estado=Cobro.Estado.PENDIENTE)
    return render_panel(request, "panel/cobros.html", "cobros", cobros=list(qs[:300]), filtro=filtro,
                        filtros=FILTROS_COBROS, hoy=hoy)


@staff_member_required
@require_POST
def cobro_cobrado(request, pk: int):
    cobro = get_object_or_404(Cobro, pk=pk)
    cobro.marcar_cobrado()
    destino = request.POST.get("next", "")
    return crud.ir_a(request, destino if destino.startswith("/panel/") else reverse("panel:cobros"))


@staff_member_required
@require_POST
def cobro_borrar(request, pk: int):
    cobro = get_object_or_404(Cobro, pk=pk)
    if cobro.estado == Cobro.Estado.COBRADO:
        return HttpResponseBadRequest("Un cobro ya cobrado tiene su ingreso en Finanzas: borrá el movimiento primero.")
    return crud.borrar_objeto(request, Cobro, pk, reverse("panel:proyecto_detalle", args=[cobro.proyecto_id]))


# --- Ficha del proyecto: cobros + horas + rendimiento -------------------------------------


def contexto_negocio(proyecto: Proyecto, *, cobro_form=None, horas_form=None, error: str = "") -> dict:
    hoy = timezone.localdate()
    rendimiento = negocio.resumen_proyecto(proyecto)
    return {
        "cobros": list(proyecto.cobros.select_related("movimiento")), "hoy": hoy,
        "cobro_form": cobro_form or CobroForm(initial={"vencimiento": hoy}),
        "horas_form": horas_form or HorasForm(initial={"fecha": hoy}),
        "registros": list(RegistroHoras.objects.filter(proyecto=proyecto)[:30]),
        "rendimiento": rendimiento, "filas_rendimiento": [
            {"moneda": m, "cobrado": t, "por_hora": rendimiento["por_hora"][m]}
            for m, t in rendimiento["cobrado"].items() if t
        ], "presupuestos": list(proyecto.presupuestos.all()),
        "error_negocio": error,
    }


def _ficha_proyecto(request, proyecto: Proyecto, status: int = 200, **kw):
    from .forms import ProyectoForm
    from .views_archivos import contexto_archivos

    return render_panel(request, "panel/proyecto_detalle.html", "proyectos", status=status, proyecto=proyecto,
                        form=ProyectoForm(instance=proyecto),
                        movimientos=list(proyecto.movimiento_set.all()[:100]),
                        **contexto_archivos(proyecto), **contexto_negocio(proyecto, **kw))


@staff_member_required
@require_POST
def proyecto_cobro_nuevo(request, pk: int):
    proyecto = get_object_or_404(Proyecto, pk=pk)
    form = CobroForm(request.POST)
    if form.is_valid():
        form.instance.proyecto = proyecto
        form.save()
        return redirect("panel:proyecto_detalle", pk=pk)
    return _ficha_proyecto(request, proyecto, status=400, cobro_form=form, error=form.resumen_errores())


@staff_member_required
@require_POST
def proyecto_horas(request, pk: int):
    proyecto = get_object_or_404(Proyecto, pk=pk)
    form = HorasForm(request.POST)
    if form.is_valid():
        form.instance.proyecto = proyecto
        form.save()
        return redirect("panel:proyecto_detalle", pk=pk)
    return _ficha_proyecto(request, proyecto, status=400, horas_form=form, error=form.resumen_errores())


@staff_member_required
@require_POST
def proyecto_horas_borrar(request, pk: int, hpk: int):
    get_object_or_404(RegistroHoras, pk=hpk, proyecto_id=pk).delete()
    return redirect("panel:proyecto_detalle", pk=pk)
