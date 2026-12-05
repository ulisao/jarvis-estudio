"""Genera una versión nueva de una pieza (guion + render) en el momento: `generar_pieza <id>`."""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.estudio.models import PiezaContenido
from apps.marketing import pipeline


class Command(BaseCommand):
    help = "Genera el guion y el render de una pieza de contenido (reel, carrusel o historia)."

    def add_arguments(self, parser):
        parser.add_argument("pieza_id", type=int)

    def handle(self, *args, **opts):
        if not settings.MARKETING_ACTIVO:
            raise CommandError("MARKETING_ACTIVO está en false: no se generó nada.")
        pieza_id = opts["pieza_id"]
        if not PiezaContenido.objects.filter(pk=pieza_id).exists():
            raise CommandError(f"La pieza {pieza_id} no existe.")
        render = pipeline.generar(pieza_id)
        if render is None:
            raise CommandError(f"La pieza {pieza_id} ya se está generando.")
        detalle = f" — {render.error}" if render.error else ""
        self.stdout.write(f"Pieza {pieza_id}, versión {render.version}: {render.estado} (US$ {render.usd}){detalle}")
        for ruta in render.archivos:
            self.stdout.write(f"  {ruta}")
