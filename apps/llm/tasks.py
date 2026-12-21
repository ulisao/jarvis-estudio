"""Tareas Celery de puntuación de leads (1.I3).

- `score_pending` (domingos 04:00): toma los leads `nuevo` que no están en un batch
  abierto y manda un batch (`LLMClient.score_leads_batch`). Guarda un `ScoreBatch`.
- `collect_scores` (cada 30 min, siempre): por cada batch abierto pide los
  resultados; si no terminó (`BatchNotReady`) sigue en la próxima pasada. Con
  resultados: `save_score` + `set_status(SUGERIDO)` y el batch queda `cerrado`.
  Sin batches abiertos no hace nada (ni llama a la API).
- Un batch abierto con más de `BATCH_MAX_AGE` (la API los vence a las 24 h) pasa a
  `fallido` y sus leads vuelven a estar disponibles.

Repo y LLM salen de `core.contracts.registry`. Las entradas de `beat_schedule` las
agrega el Despachante en `core/` (ver reporte de 1.I3).
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from core.contracts import registry
from core.contracts.ports import BatchNotReady, BudgetExceeded, LeadNotFound
from core.contracts.types import LeadStatus

from .models import ScoreBatch

log = logging.getLogger(__name__)

BATCH_MAX_AGE = timedelta(hours=29)


def expire_stale(now: datetime | None = None) -> int:
    """Marca `fallido` los batches abiertos más viejos que `BATCH_MAX_AGE`."""
    now = now or timezone.now()
    stale = ScoreBatch.objects.filter(
        status=ScoreBatch.Status.ABIERTO, created_at__lt=now - BATCH_MAX_AGE
    )
    for batch in stale:
        log.warning(
            "Batch %s vencido (creado %s) sin resultados: fallido, %d leads liberados",
            batch.batch_id, batch.created_at, len(batch.lead_ids or []),
        )
    return stale.update(status=ScoreBatch.Status.FALLIDO, closed_at=now)


def _leads_in_open_batches() -> set[int]:
    ids: set[int] = set()
    for lead_ids in ScoreBatch.objects.filter(status=ScoreBatch.Status.ABIERTO).values_list(
        "lead_ids", flat=True
    ):
        ids.update(int(i) for i in lead_ids or [])
    return ids


@shared_task(name="apps.llm.tasks.score_pending")
def score_pending() -> str | None:
    """Manda un batch con los leads `nuevo` pendientes. Devuelve el `batch_id`, o
    `None` si no había leads, no hay presupuesto (no se reintenta) o los leads están en pausa."""
    if not getattr(settings, "LEADS_ACTIVO", True):
        return None
    now = timezone.now()
    expire_stale(now)
    busy = _leads_in_open_batches()
    leads = [
        lead
        for lead in registry.get_lead_repository().list_by_status(LeadStatus.NUEVO)
        if lead.id not in busy
    ]
    if not leads:
        log.info("score_pending: no hay leads nuevos para puntuar")
        return None
    try:
        batch_id = registry.get_llm_client().score_leads_batch(leads)
    except BudgetExceeded as exc:
        log.warning("score_pending: sin presupuesto, no se puntúan %d leads (%s)", len(leads), exc)
        return None
    except Exception as exc:  # corre una vez por semana: si falla y nadie se entera, los leads esperan 7 días
        from core.alertas import avisar
        from core.notify import escape_md

        log.exception("score_pending: no se pudo mandar el batch de %d leads", len(leads))
        n = len(leads)
        avisar(
            "score_pending",
            f"⚠️ No pude mandar a puntuar {n} lead{'s' if n != 1 else ''} "
            f"({escape_md(type(exc).__name__)}). Quedan `nuevo` hasta la próxima corrida.",
        )
        return None
    ScoreBatch.objects.create(
        batch_id=batch_id, created_at=now, lead_ids=sorted({lead.id for lead in leads})
    )
    log.info("score_pending: batch %s con %d leads", batch_id, len(leads))
    return batch_id


def _apply_scores(batch: ScoreBatch, scores: list) -> tuple[int, int]:
    """Guarda los scores del batch. Devuelve (guardados, descartados)."""
    repo = registry.get_lead_repository()
    expected = {int(i) for i in batch.lead_ids or []}
    saved = 0
    for score in scores:
        if score.lead_id not in expected:
            log.warning("Batch %s: score de lead %s que no estaba en el batch", batch.batch_id, score.lead_id)
            continue
        try:
            lead = repo.save_score(score.lead_id, score)
            # Solo avanza si sigue `nuevo`: no pisa lo que Ulises haya decidido mientras tanto.
            if lead.status == LeadStatus.NUEVO:
                repo.set_status(score.lead_id, LeadStatus.SUGERIDO)
        except LeadNotFound:
            log.warning("Batch %s: el lead %s ya no existe", batch.batch_id, score.lead_id)
            continue
        saved += 1
    return saved, len(expected) - saved


@shared_task(name="apps.llm.tasks.collect_scores")
def collect_scores() -> dict[str, Any]:
    """Cobra los batches abiertos. Devuelve un resumen por estado."""
    now = timezone.now()
    summary = {"cerrados": 0, "pendientes": 0, "vencidos": expire_stale(now), "errores": 0}
    open_batches = list(ScoreBatch.objects.filter(status=ScoreBatch.Status.ABIERTO).order_by("created_at"))
    if not open_batches:
        return summary
    llm = registry.get_llm_client()
    for batch in open_batches:
        try:
            scores = llm.collect_batch(batch.batch_id)
        except BatchNotReady:
            log.info("collect_scores: batch %s todavía en proceso", batch.batch_id)
            summary["pendientes"] += 1
            continue
        except Exception:  # la API falló: queda abierto y se reintenta en 30 min
            log.exception("collect_scores: no se pudo cobrar el batch %s", batch.batch_id)
            summary["errores"] += 1
            continue
        saved, discarded = _apply_scores(batch, scores)
        closed = ScoreBatch.objects.filter(pk=batch.pk, status=ScoreBatch.Status.ABIERTO).update(
            status=ScoreBatch.Status.CERRADO,
            closed_at=timezone.now(),
            results_count=saved,
            discarded_count=discarded,
        )
        if closed:
            summary["cerrados"] += 1
            log.info(
                "collect_scores: batch %s cerrado, %d scores guardados, %d descartados",
                batch.batch_id, saved, discarded,
            )
    return summary
