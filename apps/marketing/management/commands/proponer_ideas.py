"""Corre ahora la tanda semanal de ideas de marketing: `proponer_ideas`."""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.marketing import pipeline


class Command(BaseCommand):
    help = "Propone ideas nuevas para el banco de Contenido (Haiku, filtradas por estrategia)."

    def handle(self, *args, **opts):
        if not settings.MARKETING_ACTIVO:
            raise CommandError("MARKETING_ACTIVO está en false: no se propuso nada.")
        ids = pipeline.proponer_ideas_semana() or []
        self.stdout.write(f"Ideas nuevas en el banco: {len(ids)}.")
