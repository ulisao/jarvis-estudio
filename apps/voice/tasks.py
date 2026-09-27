"""Tareas Celery de voz (2.V3)."""

from __future__ import annotations

import logging
from datetime import timedelta

from celery import shared_task
from django.db.models import Q
from django.utils import timezone

log = logging.getLogger(__name__)

TRANSCRIPT_DAYS = 30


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
