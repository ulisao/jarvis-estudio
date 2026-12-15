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

from apps.leads import aprender, demos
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
    for lead in _demos_por_armar()[:5]:
        agregar("Ventas", f"Diseñar la demo de {lead.nombre}", reverse("panel:lead_detalle", args=[lead.pk]) + "#brief",
                f"Necesita {demos.NECESIDAD_LABELS.get(lead.dossier.get('necesidad'), 'una demo').lower()}: "
                "copiá el brief de su ficha y armala con Claude.",
                acciones=[_accion("demo_hecha", lead.pk, "Ya la armé", "primary"),
                          _accion("demo_no_va", lead.pk, "No va")])
    lista.extend(_seguimientos())
    for r in _reglas_propuestas():
        agregar("Ventas", f"Jarvis aprendió algo: ¿dejo de buscar {aprender.describir(r)}?",
                reverse("panel:leads") + "?vista=aprendizaje",
                f"Descartaste {r.negativos}" + (f" ({', '.join(r.motivos[:2])})" if r.motivos else "")
                + (f" y solo {r.positivos} funcionó." if r.positivos else " y ninguno funcionó."),
                acciones=[_accion("regla_bloquear", r.pk, "No buscar más", "primary"),
                          _accion("regla_bajar", r.pk, "Bajarles el puntaje"),
                          _accion("regla_seguir", r.pk, "Seguir igual")])
    sugeridos = _leads_sugeridos()
    if sugeridos:
        agregar("Ventas", f"{sugeridos} lead{'s' if sugeridos > 1 else ''} para revisar", reverse("panel:leads"),
                "sugeridos por Jarvis")

    # Marketing
    for p in resumen.get("publicar", []):
        falta = [x for x, ok in (("archivos", p["tiene_archivos"]), ("caption", p["tiene_caption"])) if not ok]
        agregar("Marketing", f"Publicar: {p['titulo']}", p["url"],
                f"{p['hora']:%H:%M}" + (f" · falta {' y '.join(falta)}" if falta else " · listo"), urgente=bool(falta))
    from .views_aprobar import dia_a_aprobar, pendientes_de_aprobar

    dia = dia_a_aprobar()
    n_dia = pendientes_de_aprobar(dia)
    if n_dia:
        agregar("Marketing", f"Aprobar lo que sale {'mañana' if dia > hoy else 'hoy'} ({n_dia})",
                reverse("panel:marketing_aprobar"),
                "Mirá las piezas, ajustá el caption y aprobá: suben solas a su hora.",
                urgente=timezone.localtime().hour >= 18 or dia == hoy)
    # Las del día a aprobar van en su pantalla; acá quedan las otras (sueltas o de otros días).
    renders = (RenderPieza.objects.filter(estado=RenderPieza.Estado.LISTO).select_related("pieza")
               .exclude(pieza__fecha=dia))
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
    for g in GuionReel.objects.filter(semana__in=(lunes, lunes + timedelta(days=7)), grabado=False).exclude(slots__pieza__isnull=False)[:4]:
        cuando = "guion de esta semana" if g.semana == lunes else "para grabar el finde (sale la semana que viene)"
        agregar("Marketing", f"Grabar reel: {g.titulo}", reverse("panel:marketing_produccion"), cuando,
                acciones=[_accion("guion_grabado", g.pk, "Ya lo grabé")])

    from apps.marketing import aprender as aprender_radar

    for h in aprender_radar.hashtags_con_ruido()[:2]:
        agregar("Marketing", f"Jarvis aprendió algo: ¿dejo de buscar #{h['hashtag']}?",
                reverse("panel:marketing_radar"),
                f"Ya te trajo {h['cuentas']} cuentas que marcaste como fuera de tu rubro.")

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


def _demos_por_armar() -> list:
    """Leads investigados que necesitan algo y cuya demo Ulises todavía no marcó."""
    from apps.leads.models import Lead

    # El filtro por `demo` va en Python: excluir por una clave de JSON que falta descarta la fila en SQL.
    qs = Lead.objects.filter(status__in=demos.ESTADOS_CANDIDATOS).exclude(dossier={}).order_by("-score", "id")
    return [l for l in qs[:60] if (l.demo or {}).get("estado") not in DEMO_CERRADA
            and not l.dossier.get("error") and l.dossier.get("necesidad") not in (None, "ninguno")]


DEMO_CERRADA = ("hecha", "no_va")


def _demo(pk, estado: str) -> str:
    from apps.leads.models import Interaction, Lead

    lead = get_object_or_404(Lead, pk=pk)
    lead.demo = {"estado": estado, "marcada": timezone.now().isoformat()}
    lead.save(update_fields=["demo", "updated_at"])
    texto = "Demo armada a mano." if estado == "hecha" else "La demo no va."
    Interaction.objects.create(lead=lead, kind=ct.InteractionKind.NOTA.value, text=texto, extra={"origen": "panel"})
    return f"Listo, {lead.nombre} sale de la bandeja."


def _reglas_propuestas() -> list:
    from apps.leads.models import ReglaLead

    return list(ReglaLead.objects.filter(estado=ReglaLead.Estado.PROPUESTA)[:4])


def _regla(pk, estado: str) -> str:
    from apps.leads.models import ReglaLead

    regla = get_object_or_404(ReglaLead, pk=pk)
    return aprender.mensaje_decision(regla, aprender.decidir(regla, estado))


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
    "demo_hecha": lambda pk, request: _demo(pk, "hecha"),
    "demo_no_va": lambda pk, request: _demo(pk, "no_va"),
    "guion_grabado": _guion_grabado,
    "regla_bloquear": lambda pk, request: _regla(pk, "bloquear"),
    "regla_bajar": lambda pk, request: _regla(pk, "bajar"),
    "regla_seguir": lambda pk, request: _regla(pk, "rechazada"),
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
