"""Estado de cada tarea programada (2026-12, auditoría): última corrida, si anduvo y el último error.

Una fila por nombre de tarea de Celery, actualizada por las señales de `senales.py`. Sirve para la
pantalla Sistema del panel: saber en 5 segundos si la agencia está trabajando.
"""

from django.db import models


class EstadoTarea(models.Model):
    nombre = models.CharField(max_length=200, unique=True)  # nombre de Celery: apps.x.tasks.y
    ultimo_inicio = models.DateTimeField(null=True, blank=True)
    ultimo_fin = models.DateTimeField(null=True, blank=True)
    ultimo_ok = models.DateTimeField(null=True, blank=True)
    ultimo_error = models.TextField(blank=True)
    ultimo_error_en = models.DateTimeField(null=True, blank=True)
    ultimo_resultado = models.CharField(max_length=300, blank=True)
    duracion_ms = models.PositiveIntegerField(null=True, blank=True)
    corridas = models.PositiveIntegerField(default=0)
    fallas = models.PositiveIntegerField(default=0)
    en_curso = models.BooleanField(default=False)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "estado de tarea"
        verbose_name_plural = "estados de tareas"

    def __str__(self) -> str:
        return self.nombre

    @property
    def fallo_ultima(self) -> bool:
        """True si la corrida más reciente terminó con error."""
        return bool(self.ultimo_error_en and (not self.ultimo_ok or self.ultimo_error_en >= self.ultimo_ok))
