"""Modelo `Deliverable` de la Fábrica (3.F4)."""

from __future__ import annotations

from django.db import models

from core.contracts.types import Deliverable as DeliverableData
from core.contracts.types import DeliverableStatus, ServiceKind


class Deliverable(models.Model):
    """Un borrador armado por la Fábrica. Nunca se manda al cliente desde acá:
    queda en `borrador` con un link para Ulises."""

    class Estado(models.TextChoices):
        BORRADOR = DeliverableStatus.BORRADOR.value, "Borrador"
        ENVIADO = DeliverableStatus.ENVIADO.value, "Enviado"
        APROBADO = DeliverableStatus.APROBADO.value, "Aprobado"
        DESCARTADO = DeliverableStatus.DESCARTADO.value, "Descartado"

    class Kind(models.TextChoices):
        LANDING = ServiceKind.LANDING.value, "Landing"
        BOT_WHATSAPP = ServiceKind.BOT_WHATSAPP.value, "Bot de WhatsApp"
        RECEPCIONISTA = ServiceKind.RECEPCIONISTA.value, "Recepcionista IA"

    lead_id = models.PositiveIntegerField(db_index=True)  # sin FK: apps.leads es de otro agente
    kind = models.CharField(max_length=20, choices=Kind.choices)
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.BORRADOR)
    preview_url = models.URLField(blank=True, max_length=300)
    build_path = models.CharField(
        blank=True, max_length=500, help_text="Carpeta del build (landing) o JSON renderizado (bot, recepcionista)."
    )
    pages_project = models.CharField(blank=True, max_length=58, help_text="Proyecto de Cloudflare Pages.")
    content = models.JSONField(default=dict, blank=True, help_text="content.json generado.")
    pendientes = models.JSONField(default=list, blank=True, help_text='Rutas con "[COMPLETAR]".')
    modelo = models.CharField(blank=True, max_length=20)
    modelo_economico = models.BooleanField(default=False, help_text="Generado con modelo económico (Haiku).")
    error = models.TextField(blank=True)
    nota = models.TextField(
        blank=True,
        help_text="Aviso que no es un error (ej. la landing a medida falló y se armó con la plantilla de respaldo).",
    )
    preview_borrado_at = models.DateTimeField(
        null=True, blank=True, help_text="Cuándo se borró el preview de Cloudflare Pages (60 días)."
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} lead {self.lead_id} ({self.estado})"

    def to_contract(self) -> DeliverableData:
        return DeliverableData(
            id=self.pk,
            lead_id=self.lead_id,
            kind=ServiceKind(self.kind),
            estado=DeliverableStatus(self.estado),
            preview_url=self.preview_url,
            content=dict(self.content or {}),
            campos_completar=list(self.pendientes or []),
            modelo_economico=self.modelo_economico,
            error=self.error or "",
            build_path=self.build_path or "",
            created_at=self.created_at,
            nota=self.nota or "",
        )
