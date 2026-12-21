"""Pantalla Sistema (2026-12, auditoría): si cada tarea programada corrió, si falló y qué está apagado.

Lee `CELERY_BEAT_SCHEDULE` (qué debería correr y cada cuánto) y `sistema.EstadoTarea` (qué corrió de
verdad). Una tarea está *atrasada* si pasó más de una vez y media su intervalo sin terminar bien.
"""

from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Sum
from django.utils import timezone

from apps.sistema.models import EstadoTarea
from core import costs
from core.costs.models import ApiCost

from .views import render_panel

# Nombre visible de cada tarea programada (última parte del nombre de la tarea de Celery).
NOMBRES = {
    "daily_brief": ("Ventas", "Brief diario"),
    "prospect_weekly": ("Ventas", "Prospección semanal de leads"),
    "score_pending": ("Ventas", "Puntaje de leads nuevos"),
    "collect_scores": ("Ventas", "Juntar puntajes"),
    "dossiers_semanales": ("Ventas", "Dossiers de leads"),
    "anonimizar_consultas_viejas": ("Ventas", "Anonimizar consultas viejas"),
    "reencolar_consultas_trabadas": ("Ventas", "Reintentar consultas trabadas"),
    "seguimiento_leads": ("Ventas", "Borradores de seguimiento"),
    "limpiar_renders_viejos": ("Marketing", "Limpiar renders viejos"),
    "proponer_ideas_semanales": ("Marketing", "Ideas de la semana"),
    "enviar_publicaciones_del_dia": ("Marketing", "Publicaciones del día"),
    "sincronizar_metricas_ig": ("Marketing", "Métricas de Instagram"),
    "radar_semanal": ("Marketing", "Radar de competencia"),
    "guiones_reels_semana": ("Marketing", "Guiones de reels"),
    "generar_piezas_semana": ("Marketing", "Piezas de la semana"),
    "entrega_semanal": ("Marketing", "Carpeta de Drive"),
    "procesar_videos_entrada": ("Marketing", "Edición de videos"),
    "limpiar_videos": ("Marketing", "Limpiar videos"),
    "plan_semanal": ("Marketing", "Plan de publicación y tendencias"),
    "recordatorio_publicar": ("Marketing", "Recordatorio de publicar"),
    "revision_semanal": ("Día a día", "Revisión del domingo"),
    "monitor_webs": ("Día a día", "Monitor de webs de clientes"),
    "ping_healthcheck": ("Sistema", "Healthcheck"),
}

# Interruptores del `.env` que apagan partes enteras (nombre, etiqueta).
INTERRUPTORES = [
    ("LEADS_ACTIVO", "Leads automáticos"),
    ("MARKETING_ACTIVO", "Agente de marketing"),
    ("RADAR_ACTIVO", "Radar de competencia"),
    ("TENDENCIAS_ACTIVO", "Tendencias virales"),
    ("DRIVE_ACTIVO", "Drive (carpeta semanal y videos)"),
    ("DEMOS_ACTIVO", "Dossiers de leads"),
    ("IG_AUTO_ACTIVO", "Instagram de los leads"),
    ("SEGUIMIENTO_ACTIVO", "Borradores de seguimiento"),
    ("REVISION_SEMANAL_ACTIVA", "Revisión del domingo"),
    ("MONITOR_WEBS_ACTIVO", "Monitor de webs"),
]


def _todos(campo: str) -> bool:
    return str(campo).strip() in ("*", "")


def intervalo(schedule) -> timedelta:
    """Cada cuánto debería correr una entrada de la beat (aproximado, para detectar atrasos)."""
    if isinstance(schedule, (int, float)):
        return timedelta(seconds=schedule)
    if isinstance(schedule, timedelta):
        return schedule
    dow = getattr(schedule, "_orig_day_of_week", "*")
    hora = getattr(schedule, "_orig_hour", "*")
    minuto = getattr(schedule, "_orig_minute", "*")
    if not _todos(dow):
        dias = sorted(getattr(schedule, "day_of_week", range(7)) or range(7))
        huecos = [b - a for a, b in zip(dias, dias[1:] + [dias[0] + 7])]
        return timedelta(days=max(huecos))
    if not _todos(hora):
        return timedelta(days=1)
    minutos = sorted(getattr(schedule, "minute", {0}) or {0})
    if len(minutos) > 1:
        return timedelta(minutes=max(b - a for a, b in zip(minutos, minutos[1:] + [minutos[0] + 60])))
    return timedelta(hours=1)


def _cada(iv: timedelta) -> str:
    if iv >= timedelta(days=7):
        return "semanal"
    if iv >= timedelta(days=1):
        return "diaria"
    if iv >= timedelta(hours=1):
        return "cada hora"
    return f"cada {int(iv.total_seconds() // 60)} min"


def filas_tareas(ahora=None) -> list[dict]:
    ahora = ahora or timezone.now()
    estados = {e.nombre: e for e in EstadoTarea.objects.all()}
    filas = []
    for clave, entrada in (getattr(settings, "CELERY_BEAT_SCHEDULE", {}) or {}).items():
        corto = str(entrada.get("task", "")).rsplit(".", 1)[-1]
        area, etiqueta = NOMBRES.get(corto, ("Otros", corto.replace("_", " ").capitalize()))
        iv = intervalo(entrada.get("schedule"))
        e = estados.get(entrada.get("task", ""))
        if e is None or not (e.ultimo_ok or e.ultimo_error_en):
            estado = "nunca"
        elif e.fallo_ultima:
            estado = "error"
        elif e.ultimo_ok and ahora - e.ultimo_ok > iv * 1.5 + timedelta(minutes=10):
            estado = "atrasada"
        else:
            estado = "ok"
        filas.append({"clave": clave, "area": area, "etiqueta": etiqueta, "cada": _cada(iv), "estado": estado,
                      "e": e, "tarea": entrada.get("task", "")})
    orden = {"error": 0, "atrasada": 1, "nunca": 2, "ok": 3}
    return sorted(filas, key=lambda f: (orden[f["estado"]], f["area"], f["etiqueta"]))


@staff_member_required
def sistema(request):
    filas = filas_tareas()
    inicio, fin = costs.month_bounds()
    gasto = list(
        ApiCost.objects.filter(fecha__gte=inicio, fecha__lt=fin).values("proveedor", "concepto")
        .annotate(t=Sum("usd")).order_by("-t")[:15]
    )
    resumen = {k: sum(1 for f in filas if f["estado"] == k) for k in ("ok", "error", "atrasada", "nunca")}
    return render_panel(
        request, "panel/sistema.html", "sistema",
        filas=filas, resumen=resumen, gasto=gasto,
        interruptores=[(n, l, bool(getattr(settings, n, False))) for n, l in INTERRUPTORES],
        todo_bien=resumen["error"] == 0 and resumen["atrasada"] == 0,
    )
