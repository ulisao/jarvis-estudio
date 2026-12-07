from __future__ import annotations

from datetime import timedelta

from django import template
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from django.utils.safestring import mark_safe

from apps.consultas.models import Consulta
from apps.leads.models import Lead

from ..nav import GRUPOS, NAV

register = template.Library()

_P = 'fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"'
ICONS = {
    "home": '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h14V10"/>',
    "target": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4.5"/><circle cx="12" cy="12" r=".8"/>',
    "inbox": '<path d="M3 13l3-8h12l3 8"/><path d="M3 13v6h18v-6h-5l-1.5 2h-5L8 13z"/>',
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    "layers": '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/>',
    "bulb": '<path d="M9 18h6M10 21h4"/><path d="M12 3a6 6 0 0 0-4 10.5c.7.7 1 1.5 1 2.5h6c0-1 .3-1.8 1-2.5A6 6 0 0 0 12 3z"/>',
    "users": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.5-4 3-6 6.5-6s6 2 6.5 6"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18 14c2 .7 3.2 2.5 3.5 6"/>',
    "coins": '<ellipse cx="12" cy="6" rx="8" ry="3"/><path d="M4 6v6c0 1.7 3.6 3 8 3s8-1.3 8-3V6"/><path d="M4 12v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6"/>',
    "film": '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M8 4v16M16 4v16M3 9h5M3 15h5M16 9h5M16 15h5"/>',
    "gauge": '<path d="M4 18a9 9 0 1 1 16 0"/><path d="M12 14l4-5"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>',
    "bell": '<path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 21h4"/>',
    "gear": '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2"/>',
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "arrow": '<path d="M7 17L17 7M8 7h9v9"/>',
    "bolt": '<path d="M13 2L5 14h6l-1 8 8-12h-6z"/>',
    "file": '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h6"/>',
    "funnel": '<path d="M3 4h18l-7 8v6l-4 2v-8z"/>',
    "spark": '<path d="M12 3v4M12 17v4M3 12h4M17 12h4"/><path d="M12 8l1.2 2.8L16 12l-2.8 1.2L12 16l-1.2-2.8L8 12l2.8-1.2z"/>',
    "mic": '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
    "radar": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><path d="M12 12l6-6"/>',
    "chart": '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
    "pulse": '<path d="M3 12h4l2-6 4 12 2-6h6"/>',
    "wallet": '<rect x="3" y="6" width="18" height="14" rx="3"/><path d="M3 10h18M16 15h2"/>',
}


@register.simple_tag
def icon(name: str, size: int = 18):
    body = ICONS.get(name, "")
    return mark_safe(f'<svg class="ico" width="{size}" height="{size}" viewBox="0 0 24 24" {_P} aria-hidden="true">{body}</svg>')


def _avisos_sin_leer() -> int:
    from apps.bot.models import Aviso

    return Aviso.objects.filter(leido__isnull=True).count()


def _tareas_con_problemas() -> int:
    try:
        from ..views_sistema import filas_tareas

        return sum(1 for f in filas_tareas() if f["estado"] in ("error", "atrasada"))
    except Exception:  # el sidebar nunca se cae por esto
        return 0


@register.inclusion_tag("panel/partials/sidebar.html", takes_context=True)
def panel_sidebar(context):
    ahora = timezone.now()
    contadores = {
        "leads": Lead.objects.filter(
            Q(status="sugerido") | Q(status="mas_tarde", next_action_at__lte=ahora)
        ).count(),
        "consultas": Consulta.objects.filter(recibida__gte=ahora - timedelta(days=7), estado="nueva").count(),
        "avisos": _avisos_sin_leer(),
        "sistema": _tareas_con_problemas(),
    }
    activa = context.get("seccion", "")
    grupos = []
    for clave_g, titulo in GRUPOS:
        items = [
            {
                "clave": k, "label": label, "icono": ico, "url": reverse(f"panel:{k}"),
                "activa": k == activa, "badge": contadores.get(k) or None,
            }
            for k, label, ico, g in NAV if g == clave_g
        ]
        grupos.append({"titulo": titulo, "items": items})
    return {"grupos": grupos}


@register.inclusion_tag("panel/partials/spark.html")
def spark(data: dict, uid: str, tone: str = "violet"):
    return {"s": data, "uid": uid, "tone": tone}


@register.simple_tag
def static_v(ruta: str) -> str:
    """URL de un estático con `?v=<hash del contenido>`: cada cambio de CSS es una URL nueva, así
    ni el navegador ni Cloudflare sirven la hoja vieja después de un `git pull`."""
    import hashlib

    from django.contrib.staticfiles import finders
    from django.templatetags.static import static

    url = static(ruta)
    archivo = finders.find(ruta)
    if not archivo:
        return url
    try:
        with open(archivo, "rb") as f:
            return f"{url}?v={hashlib.md5(f.read(), usedforsecurity=False).hexdigest()[:10]}"
    except OSError:
        return url
