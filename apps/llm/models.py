from django.db import models
from django.utils import timezone


class ScoreBatch(models.Model):
    """Un batch de puntuación mandado a la Batch API (1.I3).

    `abierto` mientras se espera el resultado; `cerrado` cuando `collect_scores`
    guardó los scores; `fallido` si venció (más de `BATCH_MAX_AGE`) sin resultado,
    y sus leads vuelven a quedar disponibles para `score_pending`.
    """

    class Status(models.TextChoices):
        ABIERTO = "abierto", "Abierto"
        CERRADO = "cerrado", "Cerrado"
        FALLIDO = "fallido", "Fallido"

    batch_id = models.CharField(max_length=128, unique=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    lead_ids = models.JSONField(default=list)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.ABIERTO, db_index=True
    )
    closed_at = models.DateTimeField(null=True, blank=True)
    results_count = models.PositiveIntegerField(default=0)
    discarded_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "batch de puntuación"
        verbose_name_plural = "batches de puntuación"

    def __str__(self) -> str:
        return f"{self.batch_id} ({self.status}, {len(self.lead_ids or [])} leads)"
