"""`manage.py entrega_drive [--videos]`: arma ya la carpeta de Drive de la semana (y edita lo de Entrada)."""

from django.core.management.base import BaseCommand, CommandError

from apps.marketing import drive, entrega


class Command(BaseCommand):
    help = "Sube brief, ideas, guiones y piezas de la semana a Drive. Con --videos también procesa Drive → Entrada."

    def add_arguments(self, parser):
        parser.add_argument("--videos", action="store_true", help="editar también los videos crudos de Entrada")

    def handle(self, *args, videos, **opts):
        if not drive.configurado():
            raise CommandError("Google no tiene permiso de Drive: corré `manage.py google_calendar_auth` de nuevo")
        if not entrega.activo():
            raise CommandError("DRIVE_ACTIVO=false en .env")
        e = entrega.entregar_semana()
        if e is None or e.error:
            raise CommandError(f"no se pudo armar la carpeta: {getattr(e, 'error', '') or 'sin detalle'}")
        self.stdout.write(f"Carpeta de la semana: {e.link} ({len(e.subidos or {})} archivos)")
        if videos:
            for v in entrega.procesar_entrada():
                self.stdout.write(f"{'✓' if v.estado == 'listo' else '✗'} {v.nombre} {v.drive_link or v.error}")
