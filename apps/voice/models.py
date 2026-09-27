from django.db import models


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
