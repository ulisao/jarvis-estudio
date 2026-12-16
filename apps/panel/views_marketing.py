"""Agente de marketing en el panel (12.P1, 12.M3, S4/S5): render de la pieza, descarga, métricas,
grabación de pantalla y estrategia. Se usa desde la ficha (`views_contenido.pieza_detalle`)."""

from __future__ import annotations

import io
import time
import zipfile
from pathlib import Path

from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.core.cache import cache
from django.http import FileResponse, Http404, HttpResponse, HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.estudio.models import PiezaContenido
from apps.marketing import contexto, estrategia, pipeline, tasks
from apps.marketing.models import RenderPieza
from core import costs

from . import crud
from .forms import GrabacionForm, MetricasForm, PiezaForm, PublicadaForm
from .views_archivos import contexto_archivos
from .views import render_panel

R = RenderPieza.Estado
EN_CURSO = (R.PENDIENTE, R.RENDERIZANDO)
ESPERA_COLA_S = 120  # tras "Generar", cuánto se espera que aparezca el render antes de dejar de consultar
EXT_IMAGEN = (".png", ".jpg", ".jpeg", ".webp")


def gasto_del_mes() -> dict:
    """Gasto del mes de marketing: guiones (los que cuentan para el tope) e ideas, y el tope."""
    return {
        "guiones": costs.month_total_for(pipeline.CONCEPTO_GUION),
        "ideas": costs.month_total_for("marketing_ideas"),
        "tope": costs.to_usd(settings.MARKETING_TOPE_MENSUAL_USD),
    }


def _carpeta_media() -> Path:
    return (Path(settings.MEDIA_ROOT) / "marketing").resolve()


def _ruta_segura(pieza_id: int, version: int, nombre: str) -> Path | None:
    """`MEDIA_ROOT/marketing/<pieza>/<version>/<nombre>` si es un archivo común dentro de
    `MEDIA_ROOT/marketing` (sin `..`, separadores ni symlinks que escapen); si no, None."""
    if not nombre or nombre in (".", "..") or "/" in nombre or "\\" in nombre or "\x00" in nombre:
        return None
    ruta = (_carpeta_media() / str(pieza_id) / str(version) / nombre).resolve()
    if not ruta.is_relative_to(_carpeta_media()) or not ruta.is_file():
        return None
    return ruta


def _nombres(render_: RenderPieza) -> list[str]:
    return [Path(a).name for a in render_.archivos or []]


def _existentes(render_: RenderPieza) -> list[tuple[str, Path]]:
    out = []
    for n in _nombres(render_):
        ruta = _ruta_segura(render_.pieza_id, render_.version, n)
        if ruta is not None:
            out.append((n, ruta))
    return out


def _bloque_ctx(pieza: PiezaContenido, *, cola: int | None = None, error: str = "", mensaje: str = "") -> dict:
    pipeline.liberar_trabados(pieza)
    renders = list(RenderPieza.objects.filter(pieza=pieza).order_by("-version"))
    ultimo = renders[0] if renders else None
    ahora = int(time.time())
    esperando = bool(cola and ahora - cola < ESPERA_COLA_S and (ultimo is None or ultimo.creado.timestamp() < cola))
    en_curso = bool(ultimo and ultimo.estado in EN_CURSO)
    nombres = _nombres(ultimo) if ultimo else []
    video = next((n for n in nombres if n.lower().endswith(".mp4")), None) if pieza.formato == "reel" else None
    escenas = (ultimo.guion or {}).get("escenas", []) if ultimo else []
    placas = []
    if pieza.formato in ("carrusel", "historia"):
        pngs = [n for n in nombres if n.lower().endswith(EXT_IMAGEN)]
        for i, n in enumerate(pngs):
            esc = escenas[i] if i < len(escenas) and isinstance(escenas[i], dict) else {}
            sticker = esc.get("sticker", "") if pieza.formato == "historia" else ""
            placas.append({"nombre": n, "n": i + 1, "sticker": sticker})
    return {
        "pieza": pieza, "ultimo": ultimo, "renders": renders, "video": video, "placas": placas,
        "hay_archivos": bool(_existentes(ultimo)) if ultimo else False,
        "polling": esperando or en_curso,
        "en_cola": esperando and not en_curso,
        "cola": cola if esperando else None,
        "puede_generar": settings.MARKETING_ACTIVO and pieza.formato in pipeline.FORMATOS_SOPORTADOS,
        "marketing_activo": settings.MARKETING_ACTIVO,
        "error": error, "mensaje": mensaje,
    }


def render_ficha(request, pieza: PiezaContenido, *, form=None, metricas_form=None, grabacion_form=None, publicada_form=None,
                 status: int = 200, error: str = "", mensaje: str = "", cola: int | None = None):
    """La ficha completa de la pieza (formulario, render, métricas, grabación, aviso de parecidas)."""
    if form is None:
        form = PiezaForm(instance=pieza)
    subida = contexto.grabacion(pieza)
    ctx = _bloque_ctx(pieza, cola=cola, error=error, mensaje=mensaje)
    ctx.update(
        form=form,
        metricas_form=metricas_form or MetricasForm(instance=pieza),
        grabacion_form=grabacion_form or GrabacionForm(),
        publicada_form=publicada_form or PublicadaForm(),
        grabacion=subida,
        grabacion_mb=round(subida.stat().st_size / (1024 * 1024), 1) if subida else None,
        puntaje=pieza.puntaje(),
        parecidas=estrategia.parecidas(pieza),
        **contexto_archivos(pieza),
    )
    return render_panel(request, "panel/pieza_detalle.html", "contenido", status=status, **ctx)


def _bloque(request, pieza: PiezaContenido, **kw):
    """HTMX: el bloque del render. Sin HTMX: la ficha (si hay un error que mostrar) o una redirección."""
    if crud.es_htmx(request):
        return render(request, "panel/partials/render_pieza.html", _bloque_ctx(pieza, **kw))
    if kw.get("error"):
        return render_ficha(request, pieza, **kw)
    return redirect("panel:pieza_detalle", pk=pieza.pk)


# --- generar y estado ---------------------------------------------------------------


@staff_member_required
@require_POST
def pieza_generar(request, pk: int):
    pieza = get_object_or_404(PiezaContenido, pk=pk)
    if not settings.MARKETING_ACTIVO:
        return HttpResponseForbidden("El agente de marketing está apagado (MARKETING_ACTIVO).")
    if pieza.formato not in pipeline.FORMATOS_SOPORTADOS:
        return HttpResponseBadRequest("El agente genera carrusel, historia o reel.")
    pipeline.liberar_trabados(pieza)
    if RenderPieza.objects.filter(pieza=pieza, estado__in=EN_CURSO).exists():
        return _bloque(request, pieza, error="Ya hay una generación en curso para esta pieza.")
    if not cache.add(f"marketing:encolado:pieza:{pieza.pk}", 1, timeout=30):
        return _bloque(request, pieza, error="Ya hay una generación en curso para esta pieza.")
    tasks.generar_pieza.delay(pieza.pk)
    return _bloque(request, pieza, cola=int(time.time()))


@staff_member_required
def pieza_render(request, pk: int):
    pieza = get_object_or_404(PiezaContenido, pk=pk)
    cola = request.GET.get("cola", "")
    return render(request, "panel/partials/render_pieza.html",
                  _bloque_ctx(pieza, cola=int(cola) if cola.isdigit() else None))


# --- archivos (nunca un MEDIA_URL público) -------------------------------------------


@staff_member_required
def pieza_archivo(request, pk: int, version: int, nombre: str):
    render_ = get_object_or_404(RenderPieza, pieza_id=pk, version=version)
    ruta = _ruta_segura(pk, version, nombre) if nombre in _nombres(render_) else None
    if ruta is None:
        raise Http404("Archivo no encontrado")
    respuesta = FileResponse(open(ruta, "rb"))  # noqa: SIM115 (FileResponse lo cierra)
    respuesta["X-Content-Type-Options"] = "nosniff"
    respuesta["Cache-Control"] = "private, max-age=300"
    return respuesta


@staff_member_required
def pieza_descargar(request, pk: int, version: int):
    render_ = get_object_or_404(RenderPieza, pieza_id=pk, version=version)
    archivos = _existentes(render_)
    if not archivos:
        raise Http404("Sin archivos")
    formato = render_.pieza.formato
    if formato == "reel":
        _, ruta = archivos[0]
        return FileResponse(open(ruta, "rb"), as_attachment=True, filename=f"reel-{pk}-v{version}.mp4")  # noqa: SIM115
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as z:
        for nombre, ruta in archivos:
            z.write(ruta, arcname=nombre)
    respuesta = HttpResponse(buffer.getvalue(), content_type="application/zip")
    respuesta["Content-Disposition"] = f'attachment; filename="{formato}-{pk}-v{version}.zip"'
    return respuesta


# --- aprobar / rechazar ---------------------------------------------------------------


@staff_member_required
@require_POST
def render_aprobar(request, pk: int):
    render_ = get_object_or_404(RenderPieza, pk=pk)
    try:
        pipeline.aprobar(render_)
    except ValueError as exc:
        return _bloque(request, render_.pieza, error=str(exc))
    return _bloque(request, render_.pieza, mensaje="Aprobada: queda en la cola de Instagram (Marketing → Semana).")


@staff_member_required
@require_POST
def render_rechazar(request, pk: int):
    render_ = get_object_or_404(RenderPieza, pk=pk)
    try:
        pipeline.rechazar(render_, request.POST.get("motivo", ""))
    except ValueError as exc:
        return _bloque(request, render_.pieza, error=str(exc))
    return _bloque(request, PiezaContenido.objects.get(pk=render_.pieza_id), mensaje="Render rechazado.")


# --- métricas y grabación -------------------------------------------------------------


@staff_member_required
@require_POST
def pieza_metricas(request, pk: int):
    pieza = get_object_or_404(PiezaContenido, pk=pk)
    form = MetricasForm(request.POST, instance=pieza)
    if not form.is_valid():
        return render_ficha(request, PiezaContenido.objects.get(pk=pk), metricas_form=form)
    pieza = form.save(commit=False)
    if any(getattr(pieza, c) is not None for c in PiezaContenido.METRICAS):
        pieza.metricas_actualizadas = timezone.now()
    pieza.save()
    return redirect("panel:pieza_detalle", pk=pk)


@staff_member_required
@require_POST
def pieza_grabacion(request, pk: int):
    pieza = get_object_or_404(PiezaContenido, pk=pk)
    form = GrabacionForm(request.POST, request.FILES)
    if form.is_valid():
        try:
            contexto.guardar_grabacion(pieza, form.cleaned_data["archivo"])
        except ValueError as exc:
            form.add_error("archivo", str(exc))
        else:
            return redirect("panel:pieza_detalle", pk=pk)
    return render_ficha(request, pieza, grabacion_form=form)


# --- estrategia -------------------------------------------------------------------------


def estrategia_ctx(*, encolado: bool = False) -> dict:
    etiquetas = {
        "pilar": ("Pilar", dict(PiezaContenido.Pilar.choices)),
        "formato": ("Formato", dict(PiezaContenido.Formato.choices)),
        "objetivo": ("Objetivo", dict(PiezaContenido.Objetivo.choices)),
    }
    ranking = []
    for clave, valores in estrategia.ranking().items():
        titulo, nombres = etiquetas[clave]
        filas = [{"valor": v, "label": nombres.get(v, v), **d} for v, d in valores.items()]
        ranking.append({"clave": clave, "titulo": titulo, "filas": sorted(filas, key=lambda f: -f["promedio"])})
    cantidad = int(settings.MARKETING_IDEAS_POR_SEMANA)
    return {
        "ranking": ranking,
        "hay_ranking": any(d["filas"] for d in ranking),
        "datos_suficientes": estrategia.datos_suficientes(),
        "mix": estrategia.mix(cantidad),
        "ideas_por_semana": cantidad,
        "temas_recientes": estrategia.temas_recientes(),
        "marketing_activo": settings.MARKETING_ACTIVO,
        "ideas_encoladas": encolado,
    }


@staff_member_required
@require_POST
def estrategia_ideas(request):
    if not settings.MARKETING_ACTIVO:
        return HttpResponseForbidden("El agente de marketing está apagado (MARKETING_ACTIVO).")
    tasks.proponer_ideas_semanales.delay()
    return redirect(reverse("panel:marketing"))
