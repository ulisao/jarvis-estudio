"""Publicación del día (S3): placas y caption de las piezas programadas, a Telegram."""

from __future__ import annotations

import logging
from datetime import datetime, time
from pathlib import Path

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from core.contracts import registry
from core.contracts.types import MAX_PHOTO_BYTES, MAX_UPLOAD_BYTES, Button, MediaItem

from .models import PiezaContenido

log = logging.getLogger(__name__)

HORA_FALLBACK = time(19, 0)
VIDEOS = {"mp4", "mov"}


def hora_default() -> time:
    try:
        return datetime.strptime(str(settings.PUBLICACION_HORA_DEFAULT).strip(), "%H:%M").time()
    except ValueError:
        log.warning("PUBLICACION_HORA_DEFAULT inválida (%r): uso 19:00", settings.PUBLICACION_HORA_DEFAULT)
        return HORA_FALLBACK


def _esc(texto: str) -> str:
    for ch in "_*`[":
        texto = texto.replace(ch, "\\" + ch)
    return texto


def _como_codigo(texto: str) -> str:
    """Bloque monoespaciado: mantener apretado copia el caption entero."""
    return "```\n" + texto.replace("```", "'''") + "\n```"


def _clasificar(adjunto) -> str:
    ext = adjunto.nombre.rpartition(".")[2].lower()
    if adjunto.tipo == "imagen" and ext != "gif":
        return "photo"
    if adjunto.tipo == "video" and ext in VIDEOS:
        return "video"
    return "document"


def _mb(n: int) -> str:
    return f"{n / (1024 * 1024):.0f} MB"


def _archivos(pieza: PiezaContenido) -> tuple[list[MediaItem], list[str]]:
    """Archivos de la pieza en orden y notas de los que no se pueden mandar (peso o faltante)."""
    from apps.archivos import servicios

    items: list[MediaItem] = []
    salteados: list[str] = []
    for adjunto in servicios.adjuntos_de(pieza):
        kind = _clasificar(adjunto)
        ruta = servicios.ruta_segura(adjunto)
        limite = MAX_PHOTO_BYTES if kind == "photo" else MAX_UPLOAD_BYTES
        if ruta is None:
            salteados.append(f"{adjunto.nombre} (no está el archivo)")
        elif max(adjunto.tamano, Path(ruta).stat().st_size) > limite:
            salteados.append(f"{adjunto.nombre} ({_mb(adjunto.tamano)}, tope {_mb(limite)})")
        else:
            items.append(MediaItem(str(ruta), adjunto.nombre, kind))
    return items, salteados


def _formato(pieza: PiezaContenido) -> str:
    return pieza.get_formato_display().lower() or "sin formato"


def _enviar_pieza(notifier, pieza: PiezaContenido) -> None:
    items, salteados = _archivos(pieza)
    notifier.send(f"📲 Toca publicar: {_esc(pieza.idea)} ({_formato(pieza)})")
    if items:
        notifier.send_media(items)
    if salteados:
        notifier.send("⚠️ No los mando (pasan el límite de Telegram o no están): " + ", ".join(_esc(s) for s in salteados))
    botones = [[Button("✅ Publicada", callback_data=f"pub:ok:{pieza.pk}"),
                Button("⏰ Mañana", callback_data=f"pub:man:{pieza.pk}")]]
    if pieza.caption.strip():
        notifier.send(_como_codigo(pieza.caption.strip()), botones)
    else:
        notifier.send("Cuando la subas, avisame:", botones)


def _enviar_recordatorio(notifier, piezas: list[PiezaContenido]) -> None:
    lineas = [f"• #{p.pk} {_esc(p.idea)} ({_formato(p)})" for p in piezas]
    notifier.send("📲 Toca publicar, pero estas piezas no tienen archivos ni caption cargados:\n" + "\n".join(lineas))


def _con_contenido(pieza: PiezaContenido) -> bool:
    from apps.archivos import servicios

    return bool(pieza.caption.strip()) or servicios.adjuntos_de(pieza).exists()


@shared_task(name="apps.estudio.tasks.enviar_publicaciones_del_dia", ignore_result=True)
def enviar_publicaciones_del_dia() -> int:
    """Cada 15 min: manda las piezas `programado` de hoy (Córdoba) cuya hora ya pasó y que no se
    mandaron. Devuelve cuántas piezas avisó. Reclama la pieza (`enviada_telegram`) antes de mandar
    para no duplicar; si el envío falla, la libera y el próximo ciclo reintenta."""
    if not settings.PUBLICACION_AVISOS_ACTIVO:
        return 0
    ahora = timezone.localtime()
    por_defecto = hora_default()
    candidatas = PiezaContenido.objects.filter(
        estado=PiezaContenido.Estado.PROGRAMADO, fecha=ahora.date(), enviada_telegram__isnull=True
    ).order_by("hora", "id")
    vencidas = [p for p in candidatas if (p.hora or por_defecto) <= ahora.time()]
    if not vencidas:
        return 0
    notifier = registry.get_notifier()
    enviadas = 0
    vacias: list[PiezaContenido] = []
    for pieza in vencidas:
        if not _reclamar(pieza.pk, ahora):
            continue
        try:
            if _con_contenido(pieza):
                _enviar_pieza(notifier, pieza)
            else:
                vacias.append(pieza)
                continue
        except Exception:
            log.exception("publicación del día: no se pudo mandar la pieza %s", pieza.pk)
            PiezaContenido.objects.filter(pk=pieza.pk).update(enviada_telegram=None)
            continue
        enviadas += 1
    if vacias:
        try:
            _enviar_recordatorio(notifier, vacias)
            enviadas += len(vacias)
        except Exception:
            log.exception("publicación del día: no se pudo mandar el recordatorio")
            PiezaContenido.objects.filter(pk__in=[p.pk for p in vacias]).update(enviada_telegram=None)
    return enviadas


def _reclamar(pk: int, ahora) -> bool:
    return bool(PiezaContenido.objects.filter(pk=pk, enviada_telegram__isnull=True).update(enviada_telegram=ahora))


def enviar_pieza_ahora(pieza_id: int) -> bool:
    """Manda ya la pieza (botón "Reenviar a Telegram" del panel): sin mirar estado, fecha ni hora.
    Devuelve False si no existe. Si falla el envío, propaga el error y no marca nada."""
    pieza = PiezaContenido.objects.filter(pk=pieza_id).first()
    if pieza is None:
        return False
    _enviar_pieza(registry.get_notifier(), pieza)
    PiezaContenido.objects.filter(pk=pieza.pk).update(enviada_telegram=timezone.now())
    return True


@shared_task(name="apps.estudio.tasks.reenviar_pieza", ignore_result=True)
def reenviar_pieza(pieza_id: int) -> bool:
    return enviar_pieza_ahora(pieza_id)


# --- Agentes (S6): cada uno con su interruptor en settings ---------------------------------------


@shared_task(name="apps.estudio.tasks.seguimiento_leads", ignore_result=True)
def seguimiento_leads() -> int:
    """Diario 09:00: borradores de WhatsApp para leads/consultas sin respuesta (nunca los manda)."""
    if not settings.SEGUIMIENTO_ACTIVO:
        return 0
    from . import agentes

    return agentes.generar_seguimientos()


@shared_task(name="apps.estudio.tasks.revision_semanal", ignore_result=True)
def revision_semanal() -> bool:
    """Domingos 19:00: números de la semana + 3 sugerencias, por Telegram."""
    if not settings.REVISION_SEMANAL_ACTIVA:
        return False
    from django.core.cache import cache
    from django.utils import timezone

    from . import agentes

    # Una por semana ISO: si Celery reentrega la tarea no sale dos veces.
    anio, semana, _ = timezone.localdate().isocalendar()
    clave = f"estudio:revision_semanal:{anio}-{semana}"
    if not cache.add(clave, 1, timeout=8 * 24 * 3600):
        return False
    enviada = agentes.enviar_revision_semanal()
    if not enviada:
        cache.delete(clave)
    return enviada


@shared_task(name="apps.estudio.tasks.monitor_webs", ignore_result=True)
def monitor_webs() -> dict | None:
    """Cada 15 min: chequea las webs de los clientes y avisa solo si cambian de estado."""
    if not settings.MONITOR_WEBS_ACTIVO:
        return None
    from . import agentes

    return agentes.chequear_webs()
