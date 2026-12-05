"""Adjunto: archivo subido a una pieza, un proyecto o una consulta (S2)."""

from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models


def ruta_adjunto(instance, filename: str) -> str:
    from . import servicios

    return servicios.ruta_destino(instance, filename)


class Adjunto(models.Model):
    class Tipo(models.TextChoices):
        IMAGEN = "imagen", "Imagen"
        VIDEO = "video", "Video"
        DOCUMENTO = "documento", "Documento"
        TEXTO = "texto", "Texto"
        OTRO = "otro", "Otro"

    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveBigIntegerField()
    objeto = GenericForeignKey("content_type", "object_id")
    archivo = models.FileField(upload_to=ruta_adjunto, max_length=300)
    nombre = models.CharField(max_length=255)
    tipo = models.CharField(max_length=10, choices=Tipo.choices, default=Tipo.OTRO)
    tamano = models.PositiveBigIntegerField(default=0)
    orden = models.PositiveIntegerField(default=0)
    nota = models.CharField(max_length=300, blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["orden", "id"]
        indexes = [models.Index(fields=["content_type", "object_id"])]

    def __str__(self) -> str:
        return self.nombre
