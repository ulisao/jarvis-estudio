"""`python manage.py importar_notion [--solo BASE ...] [--dry-run]` (11.E3).

Trae de Notion (solo lectura) las bases del negocio a `apps.estudio`. Los ids de las bases salen
de `settings.NOTION_IMPORT_DBS`. Es idempotente: lo que ya está (por `notion_page_id`) no se toca.
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.estudio import importer
from apps.personal import notion


class Command(BaseCommand):
    help = "Importa desde Notion (solo lectura) las bases del negocio a la base de datos del panel."

    def add_arguments(self, parser):
        parser.add_argument(
            "--solo",
            action="append",
            metavar="BASE",
            help="Importa solo esa base (nombre o primera palabra; se puede repetir).",
        )
        parser.add_argument("--dry-run", action="store_true", help="Cuenta lo que se importaría sin escribir.")

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        try:
            specs = importer.find_specs(options["solo"])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        client = notion.make_client()
        if client is None:
            raise CommandError("Falta NOTION_TOKEN: no puedo leer Notion.")
        if dry_run:
            self.stdout.write("dry-run: no se escribe nada en la base.")
        failed: list[str] = []
        for spec in specs:
            database_id = (settings.NOTION_IMPORT_DBS.get(spec.base) or "").replace("-", "")
            if not database_id:
                self.stdout.write(f"{spec.base}: sin id en NOTION_IMPORT_DBS; la salteo.")
                continue
            try:
                result = importer.import_base(client, spec, database_id, dry_run=dry_run)
            except Exception as exc:  # error de Notion o de red: se sigue con las demás bases
                failed.append(spec.base)
                self.stdout.write(f"{spec.base}: ERROR {type(exc).__name__}: {exc}")
                continue
            self.stdout.write(result.line(spec.base))
            for aviso in result.avisos:
                self.stdout.write(f"  · {aviso}")
        if failed:
            raise CommandError(f"Falló la importación de: {', '.join(failed)}.")
