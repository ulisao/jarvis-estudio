"""`manage.py guiones_reels [--cantidad N]`: escribe a mano los guiones de reels de esta semana."""

from django.core.management.base import BaseCommand, CommandError

from apps.marketing import guiones


class Command(BaseCommand):
    help = "Guiones de reels hablados (Sonnet) para esta semana, aunque MARKETING_ACTIVO=false. Respeta el tope."

    def add_arguments(self, parser):
        parser.add_argument("--cantidad", type=int, default=None, help="cuántos (default GUIONES_POR_SEMANA)")

    def handle(self, *args, cantidad, **opts):
        hechos = guiones.escribir_semana(cantidad, forzar=True)
        if not hechos:
            raise CommandError("no se escribió ningún guion (tope mensual, sin API key o respuesta mal formada)")
        for g in hechos:
            self.stdout.write(f"{g.numero}. {g.titulo}\n{g.guion}\n")
