"""Registra el webhook en Telegram: `PUBLIC_BASE_URL/tg/webhook/`, con el secreto
`TELEGRAM_WEBHOOK_SECRET` solo en `secret_token` (Telegram lo manda en el header
`X-Telegram-Bot-Api-Secret-Token`; en el path quedaría en el access log).

    docker compose run --rm web python manage.py set_telegram_webhook [--drop-pending]
"""

from __future__ import annotations

import re

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.bot.telegram_api import OwnerBot, TelegramError

# Telegram: secret_token de 1–256 caracteres A-Z a-z 0-9 _ -
_SECRET_RE = re.compile(r"^[A-Za-z0-9_-]{16,256}$")


def webhook_url() -> str:
    base = (settings.PUBLIC_BASE_URL or "").rstrip("/")
    return f"{base}/tg/webhook/"


class Command(BaseCommand):
    help = "Registra el webhook de Telegram con PUBLIC_BASE_URL + TELEGRAM_WEBHOOK_SECRET."

    def add_arguments(self, parser):
        parser.add_argument(
            "--drop-pending", action="store_true", help="Descarta updates pendientes en Telegram."
        )

    def handle(self, *args, **options):
        if not settings.TELEGRAM_BOT_TOKEN:
            raise CommandError("Falta TELEGRAM_BOT_TOKEN en .env")
        secret = settings.TELEGRAM_WEBHOOK_SECRET or ""
        if not _SECRET_RE.match(secret):
            raise CommandError(
                "TELEGRAM_WEBHOOK_SECRET tiene que tener 16–256 caracteres A-Z a-z 0-9 _ - "
                "(ej.: python -c \"import secrets; print(secrets.token_urlsafe(32))\")"
            )
        base = settings.PUBLIC_BASE_URL or ""
        if not base.startswith("https://"):
            raise CommandError(f"PUBLIC_BASE_URL tiene que ser https:// (es {base!r})")
        try:
            OwnerBot().set_webhook(webhook_url(), secret, drop_pending_updates=options["drop_pending"])
        except TelegramError as exc:
            raise CommandError(f"Telegram rechazó setWebhook: {exc}") from None
        self.stdout.write(self.style.SUCCESS(f"Webhook registrado en {webhook_url()} (secreto en el header)"))
