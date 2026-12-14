from django.db import models
from django.utils import timezone


class ApiCost(models.Model):
    """Un gasto de API. Se crea solo con `core.costs.track()`."""

    class Proveedor(models.TextChoices):
        ANTHROPIC = "anthropic", "Anthropic"
        GOOGLE_PLACES = "google_places", "Google Places"
        VAPI = "vapi", "Vapi (histórico)"
        APIFY = "apify", "Apify"
        ELEVENLABS = "elevenlabs", "ElevenLabs (voz de reels)"

    fecha = models.DateTimeField(default=timezone.now, db_index=True)
    proveedor = models.CharField(max_length=32, choices=Proveedor.choices, db_index=True)
    concepto = models.CharField(max_length=200, blank=True)
    usd = models.DecimalField(max_digits=12, decimal_places=6)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-fecha", "-id"]
        verbose_name = "gasto de API"
        verbose_name_plural = "gastos de API"

    def __str__(self) -> str:
        return f"{self.fecha:%Y-%m-%d} {self.proveedor} {self.concepto} USD {self.usd}"
