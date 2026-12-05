"""Autoriza Google Calendar para la única cuenta de Ulises (4.P2).

Flujo "loopback" sin navegador en el servidor:

1. `python manage.py google_calendar_auth` imprime la URL de consentimiento.
2. Abrirla en cualquier navegador, aceptar. Google redirige a
   `http://127.0.0.1:8765/?code=...&scope=...`; la página no carga (no hay nada
   escuchando) y está bien: copiar la URL entera de la barra de direcciones.
3. `python manage.py google_calendar_auth --code '<URL o code>'` cambia el code por
   tokens y guarda el refresh token cifrado en `GoogleCredential`. Tiene que ser dentro de los
   15 minutos del paso 1: ahí quedan el `state` y el `code_verifier` de PKCE (en Redis).
4. `python manage.py google_calendar_auth --check` prueba un freeBusy de 24 h.
"""

from __future__ import annotations

from datetime import timedelta
from urllib.parse import parse_qs

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.personal import calendar as gcal


def extract_state(value: str) -> str | None:
    """El `state` de la URL de redirección (`None` si se pegó el code suelto)."""
    value = (value or "").strip()
    if "?" not in value and "state=" not in value:
        return None
    query = value.split("?", 1)[1] if "?" in value else value
    states = parse_qs(query.split("#", 1)[0]).get("state")
    return states[0] if states else None


def extract_code(value: str) -> str:
    """Acepta el `code` suelto o la URL completa de la redirección."""
    value = (value or "").strip()
    if "code=" in value or "error=" in value:
        query = value.split("?", 1)[1] if "?" in value else value
        params = parse_qs(query.split("#", 1)[0])
        if params.get("error"):
            raise CommandError(f"Google devolvió error: {params['error'][0]}")
        codes = params.get("code")
        if codes:
            return codes[0]
    if not value:
        raise CommandError("--code vacío")
    return value


class Command(BaseCommand):
    help = "Autoriza Google Calendar (OAuth de una cuenta, flujo loopback con copiar/pegar)."

    def add_arguments(self, parser):
        parser.add_argument("--code", help="code (o URL entera) al que redirigió Google después de aceptar")
        parser.add_argument(
            "--redirect-uri",
            default=gcal.DEFAULT_REDIRECT_URI,
            help=f"redirect loopback (default {gcal.DEFAULT_REDIRECT_URI}); el mismo en los dos pasos",
        )
        parser.add_argument("--check", action="store_true", help="probar la credencial con un freeBusy de 24 h")

    def handle(self, *args, code=None, redirect_uri=gcal.DEFAULT_REDIRECT_URI, check=False, **options):
        try:
            if check:
                return self._check()
            if code:
                # El paso 1 dejó el state y el verifier de PKCE en la cache (15 min).
                gcal.exchange_code(extract_code(code), redirect_uri=redirect_uri, state=extract_state(code))
                self.stdout.write(self.style.SUCCESS(
                    "Listo: Google Calendar autorizado (refresh token guardado cifrado). "
                    "Probalo con --check."
                ))
                return
            url = gcal.consent_url(redirect_uri)
        except gcal.CalendarError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(
            "1) Abrí esta URL en un navegador con la cuenta de Google de Ulises y aceptá:\n\n"
            f"{url}\n\n"
            f"2) Google redirige a {redirect_uri}/?code=... (la página no carga, es normal).\n"
            "   Copiá la URL entera de la barra de direcciones.\n"
            "3) Corré: python manage.py google_calendar_auth --code '<la URL copiada>'\n"
        )

    def _check(self):
        now = timezone.now()
        busy = gcal.free_busy(now, now + timedelta(hours=24))
        self.stdout.write(self.style.SUCCESS(
            f"OK: calendario {gcal.calendar_id()!r} responde; {len(busy)} bloque(s) ocupado(s) en las próximas 24 h."
        ))
