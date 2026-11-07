"""Renders de las piezas de Instagram (12.M2): una fila por intento de generar una pieza."""

from django.db import models


class RenderPieza(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        RENDERIZANDO = "renderizando", "Renderizando"
        LISTO = "listo", "Listo"
        FALLIDO = "fallido", "Fallido"
        APROBADO = "aprobado", "Aprobado"
        RECHAZADO = "rechazado", "Rechazado"

    pieza = models.ForeignKey("estudio.PiezaContenido", on_delete=models.CASCADE, related_name="renders")
    version = models.PositiveIntegerField()
    guion = models.JSONField(default=dict, blank=True)
    estado = models.CharField(max_length=12, choices=Estado.choices, default=Estado.PENDIENTE)
    # Rutas relativas a MEDIA_ROOT, en orden (reel.mp4 o 01.png..NN.png).
    archivos = models.JSONField(default=list, blank=True)
    usd = models.DecimalField(max_digits=8, decimal_places=4, default=0)
    error = models.TextField(blank=True)
    motivo_rechazo = models.TextField(blank=True)
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["pieza_id", "-version"]
        constraints = [models.UniqueConstraint(fields=["pieza", "version"], name="render_pieza_version_unica")]
        verbose_name = "render de pieza"
        verbose_name_plural = "renders de piezas"

    def __str__(self) -> str:
        return f"{self.pieza_id} v{self.version} ({self.estado})"
