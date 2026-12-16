"""Área de Marketing del panel (2026-12): el equipo de Instagram en pestañas.

- Semana: qué subir cada día (formato, hora y por qué), qué días no, guiones y la carpeta de Drive.
- Guiones y videos: los guiones de reels hablados, los videos editados y las entregas de Drive.
- Radar y tendencias: el brief semanal, los posts que explotaron en la competencia, posts/reels y
  sonidos virales.
- Métricas: tus publicaciones (API de Instagram), qué formato, día y hora te rinde más.

Solo lee lo que generan `apps.marketing` (no cambia modelos ajenos). El plan semanal
(`apps.marketing.plan.plan_semana`) y las tendencias (`Tendencia`) son del equipo de marketing:
si todavía no están instalados, las pestañas muestran lo que hay sin romperse.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, time, timedelta
from typing import Any

from django.apps import apps as django_apps
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.estudio.models import PiezaContenido
from apps.marketing import aprender as aprender_radar
from apps.marketing.models import (
    BriefSemanal,
    CuentaReferencia,
    EntregaSemanal,
    GuionReel,
    PostReferencia,
    PublicacionIG,
    RenderPieza,
    VideoEditado,
)

from . import views_marketing
from .markdown import render as render_markdown
from .nav import MARKETING_TABS
from .views import render_panel

log = logging.getLogger(__name__)

DIAS = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")
DIAS_CORTOS = ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom")
FORMATOS = dict(PiezaContenido.Formato.choices)


def lunes(d: date | None = None) -> date:
    d = d or timezone.localdate()
    return d - timedelta(days=d.weekday())


def _semana_param(request) -> date:
    try:
        return lunes(date.fromisoformat(request.GET.get("semana", "")))
    except ValueError:
        return lunes()


def _modelo(nombre: str):
    """Un modelo de `marketing` que puede no existir todavía (lo agrega otro equipo)."""
    try:
        return django_apps.get_model("marketing", nombre)
    except LookupError:
        return None


def _plan_semana(semana: date) -> dict[str, Any] | None:
    try:
        from apps.marketing.plan import plan_semana
    except ImportError:
        return None
    try:
        return plan_semana(semana)
    except Exception:  # el panel no se cae si el plan falla: muestra lo que hay
        log.exception("panel: plan_semana falló")
        return None


def tabs_ctx(activa: str) -> dict:
    return {"tabs": MARKETING_TABS, "tab_activa": activa}


# --- Semana ------------------------------------------------------------------------


def _hora(valor):
    """El plan manda la hora como "HH:MM"; el template la quiere como `time`."""
    if isinstance(valor, str):
        try:
            return time.fromisoformat(valor)
        except ValueError:
            return None
    return valor


def _url_pieza(pk) -> str:
    return reverse("panel:pieza_detalle", args=[pk]) if isinstance(pk, int) else ""


def _dias_de_la_semana(semana: date, plan: dict | None) -> list[dict]:
    """Siete días con lo que toca subir. Usa los slots del plan si hay; si no, las piezas con fecha."""
    hoy = timezone.localdate()
    dias = [{"fecha": semana + timedelta(days=i), "nombre": DIAS[i], "corto": DIAS_CORTOS[i],
             "es_hoy": semana + timedelta(days=i) == hoy, "items": [], "descanso": ""} for i in range(7)]
    por_fecha = {d["fecha"]: d for d in dias}
    if plan and plan.get("slots"):
        for s in plan["slots"]:
            f = s.get("fecha")
            if isinstance(f, str):
                f = date.fromisoformat(f)
            if f in por_fecha:
                por_fecha[f]["items"].append({
                    "hora": _hora(s.get("hora")), "formato": s.get("formato", ""),
                    "formato_label": FORMATOS.get(s.get("formato", ""), (s.get("formato") or "").capitalize()),
                    "titulo": s.get("titulo") or s.get("pieza_titulo") or s.get("guion_titulo") or s.get("pilar") or "",
                    "motivo": s.get("motivo", ""), "estado": s.get("estado", ""),
                    "url": s.get("url") or _url_pieza(s.get("pieza_id") or s.get("pieza")),
                })
        for d in plan.get("dias_sin_publicar") or []:
            f = d.get("fecha") if isinstance(d, dict) else None
            if isinstance(f, str):
                f = date.fromisoformat(f)
            if f in por_fecha:
                por_fecha[f]["descanso"] = d.get("motivo") or "Descanso"
    else:
        for p in PiezaContenido.objects.filter(fecha__gte=semana, fecha__lt=semana + timedelta(days=7)):
            por_fecha[p.fecha]["items"].append({
                "hora": p.hora, "formato": p.formato, "formato_label": p.get_formato_display() or "Sin formato",
                "titulo": p.idea, "motivo": "", "estado": p.estado,
                "url": _url_pieza(p.pk),
            })
    return dias


@staff_member_required
def semana(request):
    sem = _semana_param(request)
    plan = _plan_semana(sem)
    dias = _dias_de_la_semana(sem, plan)
    guiones = list(GuionReel.objects.filter(semana=sem))
    brief = BriefSemanal.objects.filter(semana__lte=sem + timedelta(days=6)).first()
    ctx = {
        **tabs_ctx("marketing"),
        "semana": sem, "fin": sem + timedelta(days=6),
        "anterior": sem - timedelta(days=7), "siguiente": sem + timedelta(days=7),
        "plan": plan or {},
        "plan_instalado": plan is not None,
        "plan_html": render_markdown(plan.get("resumen", "")) if plan and plan.get("resumen") else "",
        "dias": dias,
        "total_publicaciones": sum(len(d["items"]) for d in dias),
        "por_formato": _contar_formatos(dias),
        "mejores_horarios": (plan or {}).get("mejores_horarios") or [],
        "guiones": guiones,
        "guiones_pendientes": sum(1 for g in guiones if not g.grabado),
        "renders_para_aprobar": RenderPieza.objects.filter(estado=RenderPieza.Estado.LISTO).select_related("pieza")[:6],
        "entrega": EntregaSemanal.objects.filter(semana=sem).first(),
        "brief": brief,
        "brief_html": render_markdown(_recorte(brief.markdown)) if brief else "",
        "gasto": views_marketing.gasto_del_mes(),
        **cola_ig_ctx(),
        **_tiktok_ctx(),
    }
    return render_panel(request, "panel/marketing/semana.html", "marketing", **ctx)


def _tiktok_ctx() -> dict:
    from .views_tiktok import tiktok_ctx

    try:
        return tiktok_ctx()
    except Exception:  # la tarjeta de TikTok nunca rompe la semana
        log.exception("panel: no pude armar la tarjeta de TikTok")
        return {}


# --- Cola de Instagram (publicar lo aprobado) ------------------------------------------


def cola_ig_ctx() -> dict:
    from apps.marketing import publicar
    from apps.marketing.models import PublicacionProgramada as Prog

    pendientes = Prog.objects.filter(estado__in=(Prog.Estado.PROGRAMADA, Prog.Estado.PUBLICANDO, Prog.Estado.ERROR))
    return {
        "ig_cola": list(pendientes.select_related("pieza")[:12]),
        "ig_subidas": list(Prog.objects.filter(estado=Prog.Estado.PUBLICADA).select_related("pieza")
                           .order_by("-publicada_en")[:5]),
        "ig_activo": publicar.activo(),
    }


@staff_member_required
@require_POST
def ig_publicacion(request, pk: int):
    """Botones de la cola: publicar ahora, reintentar (mismo efecto) o cancelar."""
    from django.contrib import messages

    from apps.marketing import publicar
    from apps.marketing.models import PublicacionProgramada as Prog

    prog = get_object_or_404(Prog, pk=pk)
    accion = request.POST.get("accion", "")
    try:
        if accion in ("ahora", "reintentar"):
            publicar.publicar_ahora(prog)
            messages.success(request, "Subiendo a Instagram…" if publicar.activo() else
                             "Quedó para ya, pero la subida automática está apagada (IG_PUBLICAR_ACTIVO).")
        elif accion == "cancelar":
            publicar.cancelar(prog)
            messages.success(request, "Cancelada: no se sube.")
        else:
            return HttpResponseBadRequest("Acción inválida")
    except ValueError as exc:
        messages.error(request, str(exc))
    destino = request.POST.get("next", "")
    return redirect(destino if destino.startswith("/panel/") else reverse("panel:marketing"))


def _contar_formatos(dias: list[dict]) -> list[tuple[str, int]]:
    cuenta: dict[str, int] = defaultdict(int)
    for d in dias:
        for it in d["items"]:
            cuenta[it["formato_label"] or "Sin formato"] += 1
    return sorted(cuenta.items(), key=lambda x: -x[1])


def _recorte(markdown: str, lineas: int = 9) -> str:
    """Las primeras líneas del brief (el resto está en la pestaña Radar)."""
    utiles = [l for l in markdown.splitlines() if l.strip()]
    return "\n".join(utiles[:lineas]) + ("\n\n…" if len(utiles) > lineas else "")


# --- Guiones y videos --------------------------------------------------------------


@staff_member_required
def produccion(request):
    desde = lunes() - timedelta(weeks=3)
    por_semana: dict[date, list[GuionReel]] = defaultdict(list)
    for g in GuionReel.objects.filter(semana__gte=desde):
        por_semana[g.semana].append(g)
    ctx = {
        **tabs_ctx("marketing_produccion"),
        "semanas_guiones": [
            {"semana": s, "guiones": [(g, render_markdown(g.guion)) for g in gs]}
            for s, gs in sorted(por_semana.items(), reverse=True)
        ],
        "videos": list(VideoEditado.objects.all()[:20]),
        "entregas": list(EntregaSemanal.objects.all()[:8]),
        "esta_semana": lunes(),
    }
    return render_panel(request, "panel/marketing/produccion.html", "marketing_produccion", **ctx)


@staff_member_required
@require_POST
def guion_grabado(request, pk: int):
    g = get_object_or_404(GuionReel, pk=pk)
    g.grabado = not g.grabado
    g.save(update_fields=["grabado"])
    destino = request.POST.get("volver") or "panel:marketing_produccion"
    if destino == "semana":
        return redirect("panel:marketing")
    return redirect("panel:marketing_produccion")


# --- Radar y tendencias -----------------------------------------------------------


@staff_member_required
def radar(request):
    briefs = list(BriefSemanal.objects.all()[:12])
    elegido = None
    if request.GET.get("semana"):
        elegido = next((b for b in briefs if b.semana.isoformat() == request.GET["semana"]), None)
    elegido = elegido or (briefs[0] if briefs else None)
    hace = timezone.now() - timedelta(days=45)
    outliers = list(
        PostReferencia.objects.filter(es_outlier=True, cuenta__activa=True, fecha__gte=hace)
        .select_related("cuenta", "analisis").order_by("-factor")[:18]
    )
    from apps.marketing import analisis as analisis_mod

    patrones = analisis_mod.patrones()[:12]
    ignoradas = aprender_radar.cuentas_ignoradas()
    Tendencia = _modelo("Tendencia")
    tendencias, sonidos = [], []
    if Tendencia is not None:
        ult = Tendencia.objects.order_by("-semana").values_list("semana", flat=True).first()
        if ult:
            qs = Tendencia.objects.filter(semana=ult)
            if ignoradas:
                qs = qs.exclude(cuenta__in=ignoradas)
            tendencias = list(qs.exclude(tipo="sonido").order_by("-puntaje")[:12])
            sonidos = list(qs.filter(tipo="sonido").order_by("-usos", "-puntaje")[:10])
    ctx = {
        **tabs_ctx("marketing_radar"),
        "briefs": briefs, "brief": elegido,
        "brief_html": render_markdown(elegido.markdown) if elegido else "",
        "outliers": outliers,
        "patrones": patrones,
        "tendencias": tendencias, "sonidos": sonidos, "tendencias_instaladas": Tendencia is not None,
        "cuentas": list(CuentaReferencia.objects.all()),
        "ignorados": list(aprender_radar.Ignorado.objects.all()[:30]),
        "hashtags_ruido": aprender_radar.hashtags_con_ruido(),
    }
    return render_panel(request, "panel/marketing/radar.html", "marketing_radar", **ctx)


@staff_member_required
@require_POST
def radar_aprender(request):
    """Lo que Ulises le enseña al radar: no mirar una cuenta (competencia o viral) o un hashtag."""
    que = request.POST.get("que", "")
    motivo = request.POST.get("motivo", "")
    try:
        if que in ("pausar", "reactivar"):
            cuenta = get_object_or_404(CuentaReferencia, pk=int(request.POST.get("pk", "")))
            if que == "pausar":
                aprender_radar.pausar_cuenta(cuenta, motivo)
                messages.success(request, f"Listo, el radar deja de mirar a @{cuenta.usuario}.")
            else:
                aprender_radar.reactivar_cuenta(cuenta)
                messages.success(request, f"El radar vuelve a mirar a @{cuenta.usuario}.")
        elif que in ("cuenta", "hashtag"):
            obj = aprender_radar.ignorar(que, request.POST.get("valor", ""), motivo, request.POST.get("fuente", ""))
            messages.success(request, f"Listo, no vuelvo a traer nada de {obj}." if que == "cuenta"
                             else f"Listo, dejo de buscar {obj}.")
        elif que == "deshacer":
            aprender_radar.dejar_de_ignorar(int(request.POST.get("pk", "")))
            messages.success(request, "Deshecho: lo vuelve a tener en cuenta desde la próxima lectura.")
        else:
            return HttpResponseBadRequest("Acción desconocida")
    except ValueError:
        return HttpResponseBadRequest("Datos inválidos")
    return redirect("panel:marketing_radar")


# --- Métricas -----------------------------------------------------------------------


def _tasa(p: PublicacionIG) -> float | None:
    """Envíos×2 + guardados cada 100 alcanzados: lo que el algoritmo más premia."""
    if not p.alcance:
        return None
    return round(((p.compartidos or 0) * 2 + (p.guardados or 0)) * 100 / p.alcance, 2)


def _sumar(pubs: list[PublicacionIG], campo: str) -> int:
    return sum(getattr(p, campo) or 0 for p in pubs)


def _promedios(pubs: list[PublicacionIG], clave) -> list[dict]:
    grupos: dict[Any, list[PublicacionIG]] = defaultdict(list)
    for p in pubs:
        k = clave(p)
        if k is not None:
            grupos[k].append(p)
    filas = []
    for k, ps in grupos.items():
        alcance = [p.alcance for p in ps if p.alcance]
        tasas = [t for p in ps if (t := _tasa(p)) is not None]
        filas.append({
            "clave": k, "cantidad": len(ps),
            "alcance": round(sum(alcance) / len(alcance)) if alcance else None,
            "tasa": round(sum(tasas) / len(tasas), 2) if tasas else None,
        })
    return filas


def _formato_pub(p: PublicacionIG) -> str:
    if (p.producto or "").upper() == "REELS":
        return "Reel"
    return {"CAROUSEL_ALBUM": "Carrusel", "IMAGE": "Post", "VIDEO": "Video"}.get((p.tipo or "").upper(), p.tipo or "—")


def _franja(hora: int) -> str:
    if hora < 10:
        return "Antes de las 10"
    if hora < 13:
        return "10 a 13 h"
    if hora < 17:
        return "13 a 17 h"
    if hora < 21:
        return "17 a 21 h"
    return "Después de las 21"


@staff_member_required
def metricas(request):
    ahora = timezone.now()
    ult30 = list(PublicacionIG.objects.filter(fecha__gte=ahora - timedelta(days=30)))
    prev30 = list(PublicacionIG.objects.filter(fecha__gte=ahora - timedelta(days=60), fecha__lt=ahora - timedelta(days=30)))
    todas = list(PublicacionIG.objects.filter(fecha__gte=ahora - timedelta(days=180)).order_by("-fecha"))

    def kpi(campo):
        a, b = _sumar(ult30, campo), _sumar(prev30, campo)
        return {"valor": a, "antes": b, "delta": (round((a - b) * 100 / b) if b else None)}

    def local(p):
        return timezone.localtime(p.fecha) if p.fecha else None

    por_dia = _promedios(todas, lambda p: local(p).weekday() if p.fecha else None)
    for f in por_dia:
        f["label"] = DIAS[f["clave"]]
    por_franja = _promedios(todas, lambda p: _franja(local(p).hour) if p.fecha else None)
    for f in por_franja:
        f["label"] = f["clave"]
    por_formato = _promedios(todas, _formato_pub)
    for f in por_formato:
        f["label"] = f["clave"]

    def ordenar(filas):
        return sorted(filas, key=lambda f: (-(f["alcance"] or 0), -(f["tasa"] or 0)))

    filas = [{"p": p, "formato": _formato_pub(p), "tasa": _tasa(p)} for p in todas[:40]]
    max_alcance = max([p.alcance or 0 for p in todas] or [0])
    ctx = {
        **tabs_ctx("marketing_metricas"),
        "hay_datos": bool(todas),
        "kpis": {
            "publicaciones": {"valor": len(ult30), "antes": len(prev30),
                              "delta": round((len(ult30) - len(prev30)) * 100 / len(prev30)) if prev30 else None},
            "alcance": kpi("alcance"), "guardados": kpi("guardados"), "compartidos": kpi("compartidos"),
        },
        "por_dia": ordenar(por_dia), "por_franja": ordenar(por_franja), "por_formato": ordenar(por_formato),
        "max_alcance": max_alcance,
        "filas": filas,
        "pocos_datos": len(todas) < 12,
        "ultima_sync": PublicacionIG.objects.order_by("-actualizado").values_list("actualizado", flat=True).first(),
    }
    return render_panel(request, "panel/marketing/metricas.html", "marketing_metricas", **ctx)
