"""Sube `apps/voice/assistant.json` a Vapi (crea o actualiza el asistente). Idempotente.

    docker compose run --rm web python manage.py sync_vapi_assistant [--dry-run] [--force]

- Si el hash de la config resuelta no cambió desde el último sync, no hace nada.
- Busca el asistente por el id guardado en `VapiAssistant`; si no hay (o Vapi dice 404),
  por `name` en `GET /assistant`; si tampoco existe, lo crea.
- No pasa por `core.costs`: crear/editar un asistente no cuesta.
"""

from __future__ import annotations

import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.voice import assistant
from apps.voice.models import VapiAssistant
from apps.voice.vapi_api import VapiClient, VapiError


class Command(BaseCommand):
    help = "Crea o actualiza el asistente de Vapi desde apps/voice/assistant.json."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Imprime el JSON que mandaría, sin requests.")
        parser.add_argument("--force", action="store_true", help="Sincroniza aunque la config no haya cambiado.")

    def handle(self, *args, **options):
        try:
            config = assistant.build_config()
        except (OSError, ValueError) as exc:
            raise CommandError(f"assistant.json inválido: {exc}") from None
        name = config.get("name")
        if not name:
            raise CommandError("assistant.json no tiene 'name'")
        digest = assistant.config_hash(config)

        if options["dry_run"]:
            self.stdout.write(json.dumps(assistant.masked(config), ensure_ascii=False, indent=2))
            return

        if not settings.VAPI_PRIVATE_KEY:
            raise CommandError("Falta VAPI_PRIVATE_KEY en .env (dashboard de Vapi → API Keys → Private)")
        base = settings.PUBLIC_BASE_URL or ""
        if not base.startswith("https://"):
            raise CommandError(f"PUBLIC_BASE_URL tiene que ser https:// para el webhook de Vapi (es {base!r})")
        if not settings.VAPI_WEBHOOK_SECRET:
            self.stderr.write("Aviso: VAPI_WEBHOOK_SECRET vacío; el webhook se registra sin header de secreto.")

        record = VapiAssistant.objects.filter(name=name).first()
        if record and record.config_hash == digest and not options["force"]:
            self.stdout.write(f"Sin cambios: {name} ({record.vapi_id}). Usá --force para subirlo igual.")
            return

        client = VapiClient()
        try:
            vapi_id, action = self._push(client, name, config, record.vapi_id if record else None)
        except VapiError as exc:
            raise CommandError(f"Vapi rechazó el sync: {exc}") from None
        finally:
            client.close()

        VapiAssistant.objects.update_or_create(
            name=name,
            defaults={"vapi_id": vapi_id, "config_hash": digest, "synced_at": timezone.now()},
        )
        self.stdout.write(self.style.SUCCESS(f"Asistente {action}: {name} ({vapi_id})"))

    def _push(self, client: VapiClient, name: str, config: dict, known_id: str | None) -> tuple[str, str]:
        if known_id:
            try:
                return client.update_assistant(known_id, config)["id"], "actualizado"
            except VapiError as exc:
                if exc.status_code != 404:
                    raise
                # Lo borraron en el dashboard: se busca por nombre o se crea de nuevo.
        existing = client.find_by_name(name)
        if existing:
            return client.update_assistant(existing["id"], config)["id"], "actualizado"
        return client.create_assistant(config)["id"], "creado"
