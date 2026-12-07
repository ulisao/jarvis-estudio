"""Avisos de Jarvis guardados para el panel (2026-12, auditoría).

Ulises no mira Telegram: todo lo que antes llegaba como mensaje (resúmenes, demos, piezas,
errores) queda como un `Aviso` que se lee en el panel. Telegram es opcional (`AVISOS_TELEGRAM`).
"""

from django.db import models


class Aviso(models.Model):
    texto = models.TextField(blank=True)
    # [[{"text": ..., "callback_data": ...} | {"text": ..., "url": ...}], ...] como en Telegram
    botones = models.JSONField(default=list, blank=True)
    # [{"path": ..., "name": ..., "kind": ...}] archivos que acompañaban el aviso
    archivos = models.JSONField(default=list, blank=True)
    creado = models.DateTimeField(auto_now_add=True, db_index=True)
    leido = models.DateTimeField(null=True, blank=True)
    # Lo que respondió el bot al tocar un botón desde el panel
    respuesta = models.TextField(blank=True)

    class Meta:
        ordering = ["-creado", "-id"]
        verbose_name = "aviso"
        verbose_name_plural = "avisos"

    def __str__(self) -> str:
        return (self.texto or "(archivos)")[:60]
