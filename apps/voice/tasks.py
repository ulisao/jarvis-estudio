"""Tareas Celery de voz (2.V3, 2.V5)."""

from __future__ import annotations

import logging
from datetime import timedelta

from celery import shared_task
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from core.contracts import normalize_phone

log = logging.getLogger(__name__)

TRANSCRIPT_DAYS = 30
CALLBACK_WINDOW_HOURS = 24  # mark_callback_pending solo mira llamadas de las últimas 24 h


@shared_task(name="apps.voice.tasks.purge_transcripts")
def purge_transcripts() -> int:
    """Vacía transcript, transcript_url y recording_url de llamadas con más de 30 días.

    Conserva el resto del registro (duración, costo, resultado, resumen, lead).
    Beat propuesto: `crontab(hour=3, minute=30)` (diaria). Devuelve cuántas limpió."""
    from .models import Call

    limit = timezone.now() - timedelta(days=TRANSCRIPT_DAYS)
    qs = Call.objects.filter(created_at__lt=limit).filter(
        ~Q(transcript="") | ~Q(transcript_url="") | ~Q(recording_url="")
    )
    count = qs.update(transcript="", transcript_url="", recording_url="")
    log.info("transcripciones borradas: %s llamadas", count)
    return count


@shared_task(name="apps.voice.tasks.mark_callback_pending")
def mark_callback_pending(phone_digits: str) -> int | None:
    """Botón "Lo llamo después" (2.V5): marca `callback_pendiente` en el `Call` más
    reciente (últimas 24 h) cuyo teléfono coincide según `normalize_phone`.

    - Si ya tiene reporte y era `derivado_ahora`, pasa a `callback_agendado` (misma
      prioridad que `report.resultado_for`). Otros resultados no se tocan.
    - Si es provisional (sin reporte), solo marca el flag: `handle_report` no lo pisa,
      calcula `callback_agendado` y registra la `Interaction` `callback` en el lead.
    - Idempotente. Devuelve el id del `Call`, o None si no hay ninguno."""
    from .models import Call

    target = normalize_phone(phone_digits)
    if not target:
        log.warning("mark_callback_pending: teléfono inválido %r", phone_digits)
        return None
    since = timezone.now() - timedelta(hours=CALLBACK_WINDOW_HOURS)
    with transaction.atomic():
        candidates = (
            Call.objects.select_for_update()
            .filter(created_at__gte=since)
            .exclude(telefono="")
            .order_by("-created_at", "-id")
        )
        obj = next((c for c in candidates if normalize_phone(c.telefono) == target), None)
        if obj is None:
            log.warning("mark_callback_pending: no hay llamada de las últimas 24 h para %s", target)
            return None
        fields = []
        if not obj.callback_pendiente:
            obj.callback_pendiente = True
            fields.append("callback_pendiente")
        if obj.reportado and obj.resultado == Call.Resultado.DERIVADO_AHORA:
            obj.resultado = Call.Resultado.CALLBACK_AGENDADO
            fields.append("resultado")
        if fields:
            obj.save(update_fields=[*fields, "updated_at"])
    log.info("mark_callback_pending: call %s marcada para devolver", obj.pk)
    return obj.pk
