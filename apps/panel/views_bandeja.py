"""Bandeja de aprobación del inicio: todo lo que espera a Ulises, con el botón para resolverlo ahí mismo.

Cada ítem es un dict:

    {"area", "texto", "url", "detalle", "urgente",
     "acciones": [{"accion", "pk", "label", "estilo", "motivo"}],   # POST a panel:bandeja_accion
     "links": [{"label", "href"}],                                    # ej. abrir WhatsApp con el borrador
     "miniaturas": [url, ...]}                                        # imágenes del render a aprobar

Las acciones reusan la lógica de cada app (pipeline de marketing, demos de leads, cobros, tareas):
acá no hay reglas de negocio nuevas, solo el atajo. Nada sale hacia terceros: el borrador de
WhatsApp se abre en el teléfono de Ulises y lo manda él.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.contracts import types as ct

log = logging.getLogger(__name__)

IMAGENES = (".png", ".jpg", ".jpeg", ".webp")
MAX_RENDERS = 6
DIAS = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")
MAX_SEGUIMIENTOS = 5


def _accion(accion: str, pk: int, label: str, estilo: str = "", motivo: bool = False) -> dict:
    return {"accion": accion, "pk": pk, "label": label, "estilo": estilo, "motivo": motivo}


def _miniaturas(render) -> list[str]:
    out = []
    for a in render.archivos or []:
        nombre = Path(a).name
        if nombre.lower().endswith(IMAGENES):
            out.append(reverse("panel:pieza_archivo", args=[render.pieza_id, render.version, nombre]))
    return out[:4]


def _seguimientos() -> list[dict]:
    """Borradores de WhatsApp sin resolver cuyo lead/consulta sigue esperando."""
    from apps.consultas.models import Consulta
    from apps.estudio import agentes
    from apps.estudio.models import Seguimiento
    from apps.leads.models import Lead

    desde = timezone.now() - timedelta(days=max(1, int(settings.SEGUIMIENTO_DIAS)) * 2)
    out: list[dict] = []
    vistos: set[tuple[str, int]] = set()
    for s in Seguimiento.objects.filter(resuelto=False, creado__gte=desde):
        clave = (s.tipo, s.objeto_id)
        if clave in vistos:  # solo el más nuevo de cada lead/consulta
            continue
        vistos.add(clave)
        if s.tipo == Seguimiento.Tipo.LEAD:
            obj = Lead.objects.filter(pk=s.objeto_id, status__in=agentes.LEADS_ESPERAN).first()
            tel = obj.telefono if obj else ""
            url = reverse("panel:lead_detalle", args=[s.objeto_id])
        else:
            obj = Consulta.objects.filter(pk=s.objeto_id, estado__in=agentes.CONSULTAS_ESPERAN).first()
            tel = obj.contacto if obj and "@" not in obj.contacto else ""
            url = reverse("panel:consulta_detalle", args=[s.objeto_id])
        if obj is None:
            continue
        link = agentes._link_whatsapp(tel, s.texto) if tel else None
        out.append({
            "area": "Ventas", "texto": f"Seguimiento a {obj.nombre}", "url": url,
            "detalle": s.texto, "urgente": False, "borrador": True,
            "acciones": [_accion("seguimiento_listo", s.pk, "Listo")],
            "links": [{"label": "Abrir en WhatsApp", "href": link}] if link else [],
        })
        if len(out) >= MAX_SEGUIMIENTOS:
            break
    return out


def items(hoy, resumen: dict) -> list[dict]:
    """Lo que necesita a Ulises ahora, de todas las áreas, lo urgente arriba."""
    from apps.leads.models import Lead
    from apps.marketing.models import GuionReel, RenderPieza

    from .views import _leads_sugeridos

    lista: list[dict] = []

    def agregar(area, texto, url, detalle="", urgente=False, acciones=(), links=(), miniaturas=()):
        lista.append({"area": area, "texto": texto, "url": url, "detalle": detalle, "urgente": urgente,
                      "acciones": list(acciones), "links": list(links), "miniaturas": list(miniaturas)})

    # Ventas
    for r in resumen.get("responder", [])[:4]:
        agregar("Ventas", f"Responder a {r['titulo']}", r["url"], f"{r['tipo']} · hace {r['edad_horas']} h",
                urgente=r["edad_horas"] >= 24)
    for lead in Lead.objects.filter(demo__estado="a_confirmar").order_by("-updated_at")[:20]:
        if (lead.demo or {}).get("confirmada_panel"):
            continue
        agregar("Ventas", f"Demo para {lead.nombre}", reverse("panel:lead_detalle", args=[lead.pk]),
                "Necesita tienda online: no se armó sola. ¿La construyo igual?",
                acciones=[_accion("demo_construir", lead.pk, "Construir igual", "primary"),
                          _accion("demo_descartar", lead.pk, "No, dejar pasar")])
    lista.extend(_seguimientos())
    sugeridos = _leads_sugeridos()
    if sugeridos:
        agregar("Ventas", f"{sugeridos} lead{'s' if sugeridos > 1 else ''} para revisar", reverse("panel:leads"),
                "sugeridos por Jarvis")

    # Marketing
    for p in resumen.get("publicar", []):
        falta = [x for x, ok in (("archivos", p["tiene_archivos"]), ("caption", p["tiene_caption"])) if not ok]
        agregar("Marketing", f"Publicar: {p['titulo']}", p["url"],
                f"{p['hora']:%H:%M}" + (f" · falta {' y '.join(falta)}" if falta else " · listo"), urgente=bool(falta))
    renders = RenderPieza.objects.filter(estado=RenderPieza.Estado.LISTO).select_related("pieza")
    for r in renders[:MAX_RENDERS]:
        pieza = r.pieza
        cuando = f" · va el {DIAS[pieza.fecha.weekday()]} {pieza.fecha:%d/%m}" if pieza.fecha else ""
        agregar("Marketing", f"Aprobar: {pieza.idea}", reverse("panel:pieza_detalle", args=[pieza.pk]),
                f"{pieza.get_formato_display() if pieza.formato else 'pieza'} v{r.version}{cuando}",
                acciones=[_accion("render_aprobar", r.pk, "Aprobar", "primary"),
                          _accion("render_rechazar", r.pk, "Rechazar", motivo=True)],
                miniaturas=_miniaturas(r))
    resto = renders.count() - MAX_RENDERS
    if resto > 0:
        agregar("Marketing", f"{resto} pieza{'s' if resto > 1 else ''} más para aprobar",
                f"{reverse('panel:contenido')}?vista=tablero")
    lunes = hoy - timedelta(days=hoy.weekday())
    for g in GuionReel.objects.filter(semana=lunes, grabado=False)[:4]:
        agregar("Marketing", f"Grabar reel: {g.titulo}", reverse("panel:marketing_produccion"), "guion de esta semana",
                acciones=[_accion("guion_grabado", g.pk, "Ya lo grabé")])

    # Día a día
    for t in resumen.get("tareas", []):
        if t.get("vencida"):
            hecha = [_accion("tarea_hecha", t["id"], "Hecha")] if t.get("tipo") == "tarea" else []
            agregar("Día a día", t["titulo"], t["url"], f"vencida el {t['fecha']:%d/%m}", urgente=True, acciones=hecha)

    # Plata
    from apps.estudio.models import Cobro

    for c in Cobro.vencidos(hoy).select_related("proyecto")[:6]:
        agregar("Plata", f"Cobrar: {c.descripcion} — {c.proyecto.nombre}",
                reverse("panel:proyecto_detalle", args=[c.proyecto_id]),
                f"{c.monto:,.0f} {c.moneda} · venció el {c.vencimiento:%d/%m}".replace(",", "."), urgente=True,
                acciones=[_accion("cobro_cobrado", c.pk, "Ya cobré")])

    lista.sort(key=lambda i: not i["urgente"])
    return lista


# --- Acciones -------------------------------------------------------------------------------


def _render_aprobar(pk, request):
    from apps.marketing import pipeline
    from apps.marketing.models import RenderPieza

    pipeline.aprobar(get_object_or_404(RenderPieza, pk=pk))
    return "Pieza aprobada."


def _render_rechazar(pk, request):
    from apps.marketing import pipeline
    from apps.marketing.models import RenderPieza

    pipeline.rechazar(get_object_or_404(RenderPieza, pk=pk), request.POST.get("motivo", ""))
    return "Pieza rechazada: la próxima versión tiene en cuenta el motivo."


def _demo(pk, construir: bool) -> str:
    from apps.leads import tasks
    from apps.leads.models import Interaction, Lead

    lead = get_object_or_404(Lead, pk=pk)
    demo = dict(lead.demo or {})
    if demo.get("estado") != "a_confirmar" or demo.get("confirmada_panel"):
        return "Esa demo ya no estaba esperando."
    if construir:
        demo["confirmada_panel"] = True
        texto = "Demo de tienda online confirmada desde la bandeja."
    else:
        demo["estado"] = "descartada"
        texto = "Demo de tienda online descartada desde la bandeja."
    lead.demo = demo
    lead.save(update_fields=["demo", "updated_at"])
    Interaction.objects.create(lead=lead, kind=ct.InteractionKind.NOTA.value, text=texto, extra={"origen": "panel"})
    if construir:
        try:
            tasks.construir_demo.delay(lead.pk)
        except Exception:  # Celery caído: queda la marca
            log.exception("no se pudo encolar la demo del lead %s", lead.pk)
        return f"Armando la demo de {lead.nombre}. Te aviso cuando esté."
    return f"Listo, la demo de {lead.nombre} queda descartada."


def _guion_grabado(pk, request):
    from apps.marketing.models import GuionReel

    g = get_object_or_404(GuionReel, pk=pk)
    g.grabado = True
    g.save(update_fields=["grabado"])
    return "Marcado como grabado. Subí el video a la carpeta de Drive y Jarvis lo edita."


def _tarea_hecha(pk, request):
    from apps.estudio.models import Tarea

    t = get_object_or_404(Tarea, pk=pk)
    t.estado = Tarea.Estado.HECHA
    t.save(update_fields=["estado", "actualizada"])
    return "Tarea hecha."


def _cobro_cobrado(pk, request):
    from apps.estudio.models import Cobro

    get_object_or_404(Cobro, pk=pk).marcar_cobrado()
    return "Cobro registrado (el ingreso ya está en Finanzas)."


def _seguimiento_listo(pk, request):
    from apps.estudio.models import Seguimiento

    Seguimiento.objects.filter(pk=pk).update(resuelto=True)
    return "Seguimiento resuelto."


ACCIONES = {
    "render_aprobar": _render_aprobar,
    "render_rechazar": _render_rechazar,
    "demo_construir": lambda pk, request: _demo(pk, True),
    "demo_descartar": lambda pk, request: _demo(pk, False),
    "guion_grabado": _guion_grabado,
    "tarea_hecha": _tarea_hecha,
    "cobro_cobrado": _cobro_cobrado,
    "seguimiento_listo": _seguimiento_listo,
}


@staff_member_required
@require_POST
def accion(request):
    nombre = request.POST.get("accion", "")
    try:
        pk = int(request.POST.get("pk", ""))
    except ValueError:
        return HttpResponseBadRequest("pk inválido")
    fn = ACCIONES.get(nombre)
    if fn is None:
        return HttpResponseBadRequest("Acción desconocida")
    try:
        messages.success(request, fn(pk, request))
    except ValueError as exc:  # reglas del pipeline (ej. rechazo sin motivo)
        messages.error(request, str(exc))
    return redirect("panel:inicio")
