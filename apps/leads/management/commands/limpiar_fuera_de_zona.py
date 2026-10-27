"""Borra leads fuera de zona que Ulises todavía no trabajó (10.D2).

Dry-run por defecto: lista `id | nombre | dirección | motivo`. Con `--aplicar` borra.
Solo toca `nuevo` y `sugerido` (sin contacto) y sin historial (`Interaction`).
"""

from __future__ import annotations

from django.core.management.base import BaseCommand

from apps.leads import zona
from apps.leads.models import Lead
from core.contracts.types import LeadStatus

SIN_TRABAJAR = (LeadStatus.NUEVO.value, LeadStatus.SUGERIDO.value)


class Command(BaseCommand):
    help = "Lista (o borra con --aplicar) leads nuevos/sugeridos fuera de la zona de su búsqueda."

    def add_arguments(self, parser):
        parser.add_argument("--aplicar", action="store_true", help="Borra de verdad (default: dry-run).")

    def handle(self, *args, **opts):
        candidatos = Lead.objects.filter(status__in=SIN_TRABAJAR, interactions__isnull=True)
        total = candidatos.count()
        fuera = []
        for lead in candidatos.order_by("id"):
            if zona.listado_sin_negocio(lead.nombre, lead.localidad, " ".join(lead.types or [])):
                motivo = "listado sin negocio"
            else:
                ok, motivo = zona.en_zona(lead.localidad, address=lead.direccion)
                if ok:
                    continue
            fuera.append(lead.pk)
            self.stdout.write(f"{lead.id} | {lead.nombre} | {lead.direccion} | {motivo}")
        if opts["aplicar"]:
            borrados, _ = Lead.objects.filter(pk__in=fuera).delete()
            self.stdout.write(f"Borrados: {borrados} de {total} revisados.")
        else:
            self.stdout.write(f"Dry-run: {len(fuera)} fuera de zona de {total} revisados. Usá --aplicar.")
