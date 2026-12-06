"""Vistas base del panel (11.P1): inicio, búsqueda global y secciones "Próximamente".

Cada vista usa `render_panel(request, plantilla, seccion, **ctx)` para que el layout sepa qué ítem
del sidebar resaltar (`seccion` = clave de `nav.NAV`).
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Q, Sum
from django.shortcuts import render
from django.utils import timezone

from apps.consultas.models import Consulta
from apps.estudio.models import Compromiso, Contacto, Idea, Movimiento, PiezaContenido, Tarea
from apps.leads.models import Lead
from core import costs

from apps.estudio import hoy as hoy_srv

from . import charts

MIN_BUSQUEDA = 2


def render_panel(request, plantilla: str, seccion: str, status: int = 200, **ctx):
    ctx.setdefault("seccion", seccion)
    return render(request, plantilla, ctx, status=status)


def _leads_sugeridos() -> int:
    ahora = timezone.now()
    return Lead.objects.filter(
        Q(status="sugerido") | Q(status="mas_tarde", next_action_at__lte=ahora)
    ).count()


def _balance_mes_ars(hoy) -> Decimal:
    qs = Movimiento.objects.filter(moneda="ARS", fecha__year=hoy.year, fecha__month=hoy.month)
    total = {r["tipo"]: r["t"] or Decimal(0) for r in qs.values("tipo").annotate(t=Sum("monto"))}
    return total.get("ingreso", Decimal(0)) - total.get("gasto", Decimal(0))


def _consultas_por_dia(hoy, dias: int = 14) -> list[int]:
    desde = hoy - timedelta(days=dias - 1)
    cuenta = {desde + timedelta(days=i): 0 for i in range(dias)}
    for recibida in Consulta.objects.filter(recibida__date__gte=desde).values_list("recibida", flat=True):
        dia = timezone.localtime(recibida).date()
        if dia in cuenta:
            cuenta[dia] += 1
    return list(cuenta.values())


def _leads_por_semana(hoy, semanas: int = 8) -> list[int]:
    inicio = hoy - timedelta(weeks=semanas)
    cuenta = [0] * semanas
    for creado in Lead.objects.filter(created_at__date__gt=inicio).values_list("created_at", flat=True):
        idx = (timezone.localtime(creado).date() - inicio).days // 7
        if 0 <= idx < semanas:
            cuenta[idx] += 1
    return cuenta


@staff_member_required
def inicio(request):
    hoy = timezone.localdate()
    gasto = costs.month_total_general()  # sin Apify (tope propio)
    tope = costs.limit_for("anthropic:haiku")
    por_dia = _consultas_por_dia(hoy)
    por_semana = _leads_por_semana(hoy)
    kpis = {
        "leads_sugeridos": _leads_sugeridos(),
        "consultas_7d": Consulta.objects.filter(recibida__gte=timezone.now() - timedelta(days=7)).count(),
        "gasto_usd": gasto,
        "tope_usd": tope,
        "gasto_pct": charts.percent(gasto, tope),
        "balance_ars": _balance_mes_ars(hoy),
    }
    resumen = hoy_srv.resumen_hoy()
    ctx = {
        "bandeja": _bandeja(hoy, resumen),
        "marketing": _marketing_resumen(hoy),
        "kpis": kpis,
        "spark_consultas": charts.sparkline(por_dia),
        "spark_leads": charts.sparkline(por_semana),
        "consultas_total_14d": sum(por_dia),
        "leads_total_8s": sum(por_semana),
        "hoy": hoy,
        "resumen": resumen,
        "tareas_hoy": Tarea.objects.filter(fecha=hoy).exclude(estado="hecha"),
        "compromisos_hoy": Compromiso.objects.filter(inicio__date=hoy),
        "tareas_por_vencer": Tarea.objects.filter(
            fecha__gt=hoy, fecha__lte=hoy + timedelta(days=7)
        ).exclude(estado="hecha")[:6],
        "proxima_pieza": PiezaContenido.objects.filter(fecha__gte=hoy).exclude(estado="publicado").first(),
        "ultimas_consultas": Consulta.objects.all()[:5],
    }
    return render_panel(request, "panel/inicio.html", "inicio", **ctx)


def _bandeja(hoy, resumen: dict) -> list[dict]:
    """Lo que necesita a Ulises ahora, de todas las áreas, en una sola lista (lo más urgente arriba)."""
    from django.urls import reverse

    from apps.marketing.models import GuionReel, RenderPieza

    items: list[dict] = []

    def agregar(area, texto, url, detalle="", urgente=False):
        items.append({"area": area, "texto": texto, "url": url, "detalle": detalle, "urgente": urgente})

    for r in resumen.get("responder", [])[:4]:
        agregar("Ventas", f"Responder a {r['titulo']}", r["url"], f"{r['tipo']} · hace {r['edad_horas']} h",
                urgente=r["edad_horas"] >= 24)
    demos = sum(1 for d in Lead.objects.filter(demo__estado="a_confirmar").values_list("demo", flat=True)
                if not (d or {}).get("confirmada_panel"))
    if demos:
        agregar("Ventas", f"{demos} demo{'s' if demos > 1 else ''} de tienda online esperan tu OK",
                f"{reverse('panel:leads')}?vista=demos", "Construir igual o dejar pasar")
    sugeridos = _leads_sugeridos()
    if sugeridos:
        agregar("Ventas", f"{sugeridos} lead{'s' if sugeridos > 1 else ''} para revisar", reverse("panel:leads"),
                "sugeridos por Jarvis")
    for p in resumen.get("publicar", []):
        falta = [x for x, ok in (("archivos", p["tiene_archivos"]), ("caption", p["tiene_caption"])) if not ok]
        agregar("Marketing", f"Publicar: {p['titulo']}", p["url"],
                f"{p['hora']:%H:%M}" + (f" · falta {' y '.join(falta)}" if falta else " · listo"), urgente=bool(falta))
    listos = RenderPieza.objects.filter(estado=RenderPieza.Estado.LISTO).count()
    if listos:
        agregar("Marketing", f"{listos} pieza{'s' if listos > 1 else ''} para aprobar",
                f"{reverse('panel:contenido')}?vista=tablero", "carruseles e historias generados")
    sin_grabar = GuionReel.objects.filter(semana=hoy - timedelta(days=hoy.weekday()), grabado=False).count()
    if sin_grabar:
        agregar("Marketing", f"{sin_grabar} guion{'es' if sin_grabar > 1 else ''} de reel para grabar",
                reverse("panel:marketing_produccion"), "esta semana")
    for t in resumen.get("tareas", []):
        if t.get("vencida"):
            agregar("Día a día", t["titulo"], t["url"], f"vencida el {t['fecha']:%d/%m}", urgente=True)
    for c in resumen.get("cobrar", []):
        if c.get("vencido"):
            agregar("Plata", f"Cobrar: {c['titulo']}", c["url"], c.get("detalle", ""), urgente=True)
    items.sort(key=lambda i: not i["urgente"])
    return items


def _marketing_resumen(hoy) -> dict:
    from apps.marketing.models import PublicacionIG

    lunes = hoy - timedelta(days=hoy.weekday())
    semana = PiezaContenido.objects.filter(fecha__gte=lunes, fecha__lt=lunes + timedelta(days=7))
    hace30 = timezone.now() - timedelta(days=30)
    return {
        "planeadas": semana.count(),
        "publicadas": semana.filter(estado="publicado").count(),
        "alcance_30d": PublicacionIG.objects.filter(fecha__gte=hace30).aggregate(t=Sum("alcance"))["t"],
    }


@staff_member_required
def buscar(request):
    q = (request.GET.get("q") or "").strip()
    grupos = []
    if len(q) >= MIN_BUSQUEDA:
        from django.urls import reverse

        def tope(qs):
            return list(qs[:5])

        leads = tope(Lead.objects.filter(Q(nombre__icontains=q) | Q(rubro__icontains=q)))
        consultas = tope(
            Consulta.objects.filter(Q(nombre__icontains=q) | Q(negocio__icontains=q) | Q(detalle__icontains=q))
        )
        contactos = tope(Contacto.objects.filter(Q(nombre__icontains=q) | Q(relacion__icontains=q)))
        tareas = tope(Tarea.objects.filter(Q(titulo__icontains=q) | Q(notas__icontains=q)))
        ideas = tope(Idea.objects.filter(Q(titulo__icontains=q) | Q(notas__icontains=q)))
        grupos = [
            ("Leads", [(x.nombre, x.rubro, reverse("panel:lead_detalle", args=[x.pk])) for x in leads]),
            ("Consultas", [(x.nombre, x.negocio, reverse("panel:consulta_detalle", args=[x.pk])) for x in consultas]),
            ("Contactos", [(x.nombre, x.relacion, reverse("panel:contacto_detalle", args=[x.pk])) for x in contactos]),
            ("Tareas", [(x.titulo, x.get_estado_display(), reverse("panel:agenda")) for x in tareas]),
            ("Ideas", [(x.titulo, x.etiqueta, reverse("panel:ideas")) for x in ideas]),
        ]
        grupos = [(n, items) for n, items in grupos if items]
    return render(request, "panel/partials/buscar.html", {"q": q, "grupos": grupos, "corta": len(q) < MIN_BUSQUEDA})


@staff_member_required
def proximamente(request, seccion: str, clave: str):
    return render_panel(request, "panel/proximamente.html", clave, titulo=seccion)
