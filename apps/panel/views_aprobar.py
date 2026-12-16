"""Aprobar el día (2026-12): a la noche Ulises entra, mira lo que sale mañana y lo aprueba.

Una pantalla por día (por defecto, mañana): cada publicación del plan con todas sus placas (o el
video del reel), el caption editable y los botones. Aprobar = programar la subida a Instagram a la
hora del plan (`pipeline.aprobar` → `publicar.programar`); nada sube sin este paso. Rechazar con
motivo pide otra versión en el momento (el motivo va de feedback al guion).
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from pathlib import Path

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.estudio.models import PiezaContenido
from apps.marketing.models import PublicacionProgramada, RenderPieza, SlotPublicacion

from .views import render_panel
from .views_marketing_hub import DIAS, tabs_ctx

log = logging.getLogger(__name__)

R = RenderPieza.Estado
IMAGENES = (".png", ".jpg", ".jpeg", ".webp")
VIDEOS = (".mp4", ".mov")
HORA_NOCHE = 6  # antes de las 6 de la mañana, "mañana" todavía es hoy


def dia_a_aprobar(ahora=None) -> date:
    ahora = ahora or timezone.localtime()
    return ahora.date() if ahora.hour < HORA_NOCHE else ahora.date() + timedelta(days=1)


def _fecha(request) -> date:
    try:
        return date.fromisoformat(request.GET.get("fecha", ""))
    except ValueError:
        return dia_a_aprobar()


def _render_actual(pieza: PiezaContenido) -> RenderPieza | None:
    return RenderPieza.objects.filter(pieza=pieza).order_by("-version").first()


def _medios(render: RenderPieza) -> dict:
    imagenes, videos = [], []
    for a in render.archivos or []:
        nombre = Path(a).name
        url = reverse("panel:pieza_archivo", args=[render.pieza_id, render.version, nombre])
        if nombre.lower().endswith(IMAGENES):
            imagenes.append(url)
        elif nombre.lower().endswith(VIDEOS):
            videos.append(url)
    return {"imagenes": imagenes, "videos": videos}


def _estado(render: RenderPieza | None, prog: PublicacionProgramada | None) -> tuple[str, str]:
    """(clave, texto) de dónde está la publicación."""
    if prog is not None:
        P = PublicacionProgramada.Estado
        if prog.estado == P.PUBLICADA:
            return "publicado", "Publicada"
        if prog.estado == P.ERROR:
            return "error", f"No se pudo subir: {prog.error}"
        if prog.estado in (P.PROGRAMADA, P.PUBLICANDO):
            return "aprobado", "Aprobada: sale sola a la hora"
    if render is None:
        return "falta", "Todavía no se generó: Jarvis la prepara a las 13 y a las 18"
    if render.estado in (R.PENDIENTE, R.RENDERIZANDO):
        return "generando", "Generándose…"
    if render.estado == R.FALLIDO:
        return "error", f"Falló (se reintenta sola): {render.error}"
    if render.estado == R.RECHAZADO:
        return "generando", "La rechazaste: viene otra versión"
    if render.estado == R.APROBADO:
        return "aprobado", "Aprobada"
    return "listo", "Para aprobar"


def items_del_dia(fecha: date) -> list[dict]:
    from apps.marketing import pipeline

    pipeline.liberar_trabados()
    slots = list(SlotPublicacion.objects.filter(fecha=fecha).select_related("pieza", "guion"))
    piezas_en_slot = {s.pieza_id for s in slots if s.pieza_id}
    sueltas = PiezaContenido.objects.filter(fecha=fecha).exclude(pk__in=piezas_en_slot).exclude(formato="")
    filas: list[tuple] = [(s.hora, s, s.pieza) for s in slots] + [(p.hora, None, p) for p in sueltas]
    filas.sort(key=lambda f: (f[0] is None, f[0]))
    out = []
    for hora, slot, pieza in filas:
        formato = (slot.formato if slot else "") or (pieza.formato if pieza else "")
        item = {
            "hora": hora, "formato": formato, "slot": slot, "pieza": pieza, "render": None,
            "prog": None, "imagenes": [], "videos": [], "caption": "", "titulo": "",
            "pide_caption": formato in ("carrusel", "reel", "post"),
        }
        if pieza is None:
            if slot and slot.guion:
                item["titulo"] = slot.guion.titulo
                item["estado"], item["estado_texto"] = "manual", "Reel hablado: lo grabás vos con el guion"
                item["puede_generar"] = True
            else:
                item["titulo"] = "Sin pieza todavía"
                item["estado"], item["estado_texto"] = "falta", "Jarvis busca o pide una idea a las 13 y a las 18"
            out.append(item)
            continue
        render = _render_actual(pieza)
        prog = PublicacionProgramada.objects.filter(render=render).first() if render else None
        item.update(
            titulo=pieza.idea, render=render, prog=prog,
            caption=pieza.caption or str(((render.guion if render else None) or {}).get("caption") or ""),
        )
        if render is not None:
            item.update(_medios(render))
        item["estado"], item["estado_texto"] = _estado(render, prog)
        out.append(item)
    return out


@staff_member_required
def aprobar_dia(request):
    from apps.marketing import publicar

    fecha = _fecha(request)
    items = items_del_dia(fecha)
    hoy = timezone.localdate()
    ctx = {
        **tabs_ctx("marketing_aprobar"),
        "fecha": fecha, "dia_nombre": DIAS[fecha.weekday()],
        "es_manana": fecha == hoy + timedelta(days=1), "es_hoy": fecha == hoy,
        "anterior": fecha - timedelta(days=1), "siguiente": fecha + timedelta(days=1),
        "items": items,
        "para_aprobar": sum(1 for i in items if i["estado"] == "listo"),
        "ig_activo": publicar.activo(),
    }
    return render_panel(request, "panel/marketing/aprobar.html", "marketing", **ctx)


def pendientes_de_aprobar(fecha: date | None = None) -> int:
    """Cuántas publicaciones del día (por defecto, el que toca aprobar) esperan la aprobación."""
    return sum(1 for i in items_del_dia(fecha or dia_a_aprobar()) if i["estado"] == "listo")


def _guardar_caption(pieza: PiezaContenido, caption: str | None) -> None:
    if caption is None:
        return
    caption = caption.replace("\r\n", "\n").strip()[:2200]
    if caption != pieza.caption:
        pieza.caption = caption
        pieza.save(update_fields=["caption"])


def _aprobar(render: RenderPieza, caption: str | None) -> str | None:
    """Aprueba; devuelve un error para mostrar o None."""
    from apps.marketing import pipeline

    pieza = render.pieza
    _guardar_caption(pieza, caption)
    if pieza.formato in ("carrusel", "reel", "post") and not (pieza.caption or "").strip():
        return f"«{pieza.idea}» necesita un caption antes de aprobarla."
    try:
        pipeline.aprobar(render)
    except ValueError as exc:
        return str(exc)
    return None


@staff_member_required
@require_POST
def aprobar_dia_accion(request):
    from apps.marketing import pipeline, tasks

    accion = request.POST.get("accion", "")
    volver = request.POST.get("next", "")
    destino = volver if volver.startswith("/panel/") else reverse("panel:marketing_aprobar")

    if accion == "aprobar_todo":
        try:
            fecha = date.fromisoformat(request.POST.get("fecha", ""))
        except ValueError:
            return HttpResponseBadRequest("Fecha inválida")
        hechas, errores = 0, []
        for item in items_del_dia(fecha):
            if item["estado"] != "listo":
                continue
            error = _aprobar(item["render"], request.POST.get(f"caption_{item['render'].pk}"))
            if error:
                errores.append(error)
            else:
                hechas += 1
        if hechas:
            messages.success(request, f"Aprobadas {hechas}: salen solas a su hora.")
        for e in errores:
            messages.error(request, e)
        return redirect(destino)

    if accion == "generar":
        from apps.marketing import preparar

        slot = get_object_or_404(SlotPublicacion.objects.select_related("guion", "pieza"), pk=request.POST.get("slot"))
        try:
            pieza = preparar.reel_desde_guion(slot)
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect(destino)
        try:
            tasks.generar_pieza.delay(pieza.pk)
        except Exception:
            log.exception("aprobar: no se pudo encolar el reel animado de %s", pieza.pk)
        messages.success(
            request, f"Armando el reel animado de «{pieza.idea}» con el mismo contenido (tarda unos minutos). "
            "Aparece acá para aprobar."
        )
        return redirect(destino)

    render = get_object_or_404(RenderPieza.objects.select_related("pieza"), pk=request.POST.get("render"))
    if accion == "aprobar":
        error = _aprobar(render, request.POST.get("caption"))
        if error:
            messages.error(request, error)
        else:
            messages.success(request, f"Aprobada: «{render.pieza.idea}» sale sola a su hora.")
    elif accion == "caption":
        _guardar_caption(render.pieza, request.POST.get("caption"))
        messages.success(request, "Caption guardado.")
    elif accion == "rechazar":
        try:
            pipeline.rechazar(render, request.POST.get("motivo", ""))
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect(destino)
        try:
            tasks.generar_pieza.delay(render.pieza_id)  # la versión nueva, ya
        except Exception:
            log.exception("aprobar: no se pudo encolar la versión nueva de %s", render.pieza_id)
        messages.success(request, "Rechazada: ya estoy haciendo otra versión con tu comentario (tarda unos minutos).")
    else:
        return HttpResponseBadRequest("Acción inválida")
    return redirect(destino)
