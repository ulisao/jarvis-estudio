from django.db import models
from django.utils import timezone


class VapiAssistant(models.Model):
    """Asistente sincronizado en Vapi (lo escribe `manage.py sync_vapi_assistant`)."""

    name = models.CharField(max_length=100, unique=True)
    vapi_id = models.CharField(max_length=100)
    config_hash = models.CharField(max_length=64)
    synced_at = models.DateTimeField()

    class Meta:
        verbose_name = "asistente de Vapi"
        verbose_name_plural = "asistentes de Vapi"

    def __str__(self) -> str:
        return f"{self.name} ({self.vapi_id})"


class Call(models.Model):
    """Una llamada de Vapi (2.V3).

    Se crea provisional (`reportado=False`) cuando llega una tool-call con datos del
    cliente (`request_human_now` / `schedule_callback`) y se completa con el
    `end-of-call-report`. `lead_id` es un entero (sin FK): los leads se manejan por
    `get_lead_repository()`, nunca con modelos de `apps.leads`.
    """

    class Resultado(models.TextChoices):
        DERIVADO_AHORA = "derivado_ahora", "Derivado ahora"
        CALLBACK_AGENDADO = "callback_agendado", "Callback agendado"
        SIN_DATOS = "sin_datos", "Sin datos"
        ABANDONO = "abandono", "Abandono"

    vapi_call_id = models.CharField(max_length=100, unique=True)
    duracion_seg = models.PositiveIntegerField(default=0)
    costo_usd = models.DecimalField(max_digits=10, decimal_places=4, default=0)
    resultado = models.CharField(max_length=30, blank=True, default="")
    resumen = models.TextField(blank=True, default="")
    lead_id = models.PositiveIntegerField(null=True, blank=True, db_index=True)
    nombre = models.CharField(max_length=200, blank=True, default="")
    telefono = models.CharField(max_length=50, blank=True, default="")
    negocio = models.CharField(max_length=200, blank=True, default="")
    callback_pendiente = models.BooleanField(default=False)
    callback_resuelto_en = models.DateTimeField(null=True, blank=True)  # 2.V6: cuándo se devolvió
    derivado = models.BooleanField(default=False)  # hubo request_human_now
    ended_reason = models.CharField(max_length=100, blank=True, default="")
    transcript = models.TextField(blank=True, default="")
    transcript_url = models.URLField(max_length=500, blank=True, default="")
    recording_url = models.URLField(max_length=500, blank=True, default="")
    reportado = models.BooleanField(default=False)  # llegó el end-of-call-report
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "llamada"
        verbose_name_plural = "llamadas"
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        quien = self.nombre or self.telefono or "anónimo"
        return f"{self.created_at:%Y-%m-%d %H:%M} · {quien} · {self.resultado or '—'}"
