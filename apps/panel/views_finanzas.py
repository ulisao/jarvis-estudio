"""Finanzas: alta rápida, totales por mes y moneda, barras de 6 meses y desglose por categoría (11.P4)."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Q, Sum
from django.db.models.functions import TruncMonth
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.estudio.models import Contacto, Movimiento

from . import charts, crud
from .forms import MovimientoForm, MovimientoRapidoForm
from .views import render_panel

MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
MONEDAS = ("ARS", "USD")
CERO = Decimal(0)
SIN_CATEGORIA = "Sin categoría"


def _sumas(qs) -> dict[tuple[str, str], Decimal]:
    return {(r["moneda"], r["tipo"]): r["t"] or CERO for r in qs.values("moneda", "tipo").annotate(t=Sum("monto"))}


def _ultimos_meses(primero, n: int = 6) -> list:
    meses = [primero]
    for _ in range(n - 1):
        meses.append(crud.mes_anterior(meses[-1]))
    return meses[::-1]


def _grafico_ars(primero):
    meses = _ultimos_meses(primero)
    fin = crud.mes_siguiente(primero)
    por_mes: dict = defaultdict(lambda: {"ingreso": CERO, "gasto": CERO})
    filas = (Movimiento.objects.filter(moneda="ARS", fecha__gte=meses[0], fecha__lt=fin)
             .annotate(m=TruncMonth("fecha")).values("m", "tipo").annotate(t=Sum("monto")))
    for r in filas:
        m = r["m"].date() if hasattr(r["m"], "date") else r["m"]
        por_mes[m.replace(day=1)][r["tipo"]] += r["t"] or CERO
    return charts.bars([(MESES[m.month - 1], por_mes[m]["ingreso"], por_mes[m]["gasto"]) for m in meses])


def _cliente(valor):
    """Contacto elegido en el filtro `?cliente=<id>` de finanzas (None si no hay o es inválido)."""
    return Contacto.objects.filter(pk=int(valor)).first() if str(valor or "").isdigit() else None


def finanzas_ctx(primero, cliente=None, **extra) -> dict:
    fin = crud.mes_siguiente(primero)
    qs = Movimiento.objects.filter(fecha__gte=primero, fecha__lt=fin)
    if cliente is not None:
        qs = qs.filter(Q(cliente=cliente) | Q(proyecto__cliente=cliente))
    sumas = _sumas(qs)
    totales = []
    for moneda in MONEDAS:
        ing, gas = sumas.get((moneda, "ingreso"), CERO), sumas.get((moneda, "gasto"), CERO)
        totales.append({"moneda": moneda, "ingresos": ing, "gastos": gas, "balance": ing - gas})
    categorias = {}
    for moneda in MONEDAS:
        acum: dict[str, Decimal] = defaultdict(lambda: CERO)
        for r in qs.filter(moneda=moneda, tipo="gasto").values("categoria").annotate(t=Sum("monto")):
            acum[r["categoria"] or SIN_CATEGORIA] += r["t"] or CERO
        total = sum(acum.values(), CERO)
        categorias[moneda] = [
            {"categoria": c, "total": t, "pct": charts.percent(t, total)}
            for c, t in sorted(acum.items(), key=lambda x: -x[1])
        ]
    return {
        "mes": crud.mes_str(primero), "primero": primero,
        "anterior": crud.mes_str(crud.mes_anterior(primero)), "siguiente": crud.mes_str(fin),
        "cliente": cliente, "clientes": Contacto.objects.filter(movimientos__isnull=False).distinct().order_by("nombre"),
        "totales": totales, "categorias": categorias, "grafico": _grafico_ars(primero),
        "movimientos": list(qs.select_related("proyecto")[:300]),
        "form": MovimientoRapidoForm(initial={"fecha": timezone.localdate()}),
        **extra,
    }


def _primero(valor):
    return crud.parse_mes(valor, timezone.localdate())


@staff_member_required
def finanzas(request):
    return render_panel(request, "panel/finanzas.html", "finanzas", **finanzas_ctx(_primero(request.GET.get("mes")), _cliente(request.GET.get("cliente"))))


@staff_member_required
@require_POST
def movimiento_crear(request):
    primero = _primero(request.POST.get("mes"))
    form = MovimientoRapidoForm(request.POST)
    destino = f"{reverse('panel:finanzas')}?mes={crud.mes_str(primero)}"
    if form.is_valid():
        form.save()
        return crud.responder_lista(request, "panel/partials/finanzas_cuerpo.html", finanzas_ctx(primero), destino)
    ctx = finanzas_ctx(primero, error=form.resumen_errores())
    if crud.es_htmx(request):
        return render(request, "panel/partials/finanzas_cuerpo.html", ctx)
    return render_panel(request, "panel/finanzas.html", "finanzas", **ctx)


@staff_member_required
def movimiento_editar(request, pk: int):
    return crud.editar_simple(request, Movimiento, MovimientoForm, pk, seccion="finanzas", titulo="Editar movimiento",
                              volver=reverse("panel:finanzas"))


@staff_member_required
@require_POST
def movimiento_borrar(request, pk: int):
    primero = _primero(request.POST.get("mes"))
    return crud.borrar_objeto(request, Movimiento, pk, f"{reverse('panel:finanzas')}?mes={crud.mes_str(primero)}")
