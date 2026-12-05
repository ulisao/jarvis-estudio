"""`manage.py radar [--agregar @usuario ...] [--solo-leer]`: corre el radar de competencia a mano."""

from django.core.management.base import BaseCommand, CommandError

from apps.marketing import radar
from apps.marketing.models import CuentaReferencia


class Command(BaseCommand):
    help = "Radar de competencia: agrega cuentas, lee con Apify y escribe el brief (aunque RADAR_ACTIVO=false)."

    def add_arguments(self, parser):
        parser.add_argument("--agregar", nargs="*", default=[], help="@usuario o link a agregar como competencia")
        parser.add_argument("--solo-leer", action="store_true", help="lee y marca outliers, sin brief (sin Sonnet)")

    def handle(self, *args, agregar, solo_leer, **opts):
        for texto in agregar:
            try:
                usuario = radar.normalizar_usuario(texto)
            except ValueError as exc:
                raise CommandError(f"{texto}: {exc}") from None
            _, nueva = CuentaReferencia.objects.get_or_create(usuario=usuario)
            self.stdout.write(f"{'+' if nueva else '='} @{usuario}")
        if not radar.cuentas_activas():
            raise CommandError("no hay cuentas activas")
        try:
            leido = radar.leer_cuentas()
            self.stdout.write(f"Leídas {leido['cuentas']} cuentas, {leido['posts']} posts.")
        except (radar.RadarError, radar.BudgetExceeded) as exc:
            self.stderr.write(f"No se pudo leer: {exc}. Sigo con lo guardado.")
        self.stdout.write(f"Outliers: {radar.marcar_outliers()}.")
        if solo_leer:
            return
        brief = radar.escribir_brief(radar.datos_brief())
        if brief is None:
            raise CommandError("tope mensual del brief alcanzado (RADAR_TOPE_MENSUAL_USD)")
        self.stdout.write(brief.markdown)
