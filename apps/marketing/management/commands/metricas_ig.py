"""`manage.py metricas_ig [--token TOKEN]`: guarda el token de la API de Instagram y trae las métricas."""

from django.core.management.base import BaseCommand, CommandError

from apps.marketing import instagram_api


class Command(BaseCommand):
    help = "Trae las métricas del Instagram del estudio (y opcionalmente guarda un token nuevo, cifrado)."

    def add_arguments(self, parser):
        parser.add_argument("--token", default="", help="token largo nuevo (reemplaza el guardado)")

    def handle(self, *args, token, **opts):
        if token:
            instagram_api.guardar_token(token.strip())
            self.stdout.write("Token guardado (cifrado).")
        if not instagram_api.configurado():
            raise CommandError("falta INSTAGRAM_ACCESS_TOKEN en .env (o pasá --token)")
        try:
            res = instagram_api.sincronizar()
        except instagram_api.InstagramApiError as exc:
            raise CommandError(str(exc)) from None
        self.stdout.write(
            f"{res.publicaciones} publicaciones, {res.piezas_actualizadas} piezas actualizadas, "
            f"{res.sin_insights} sin insights."
        )
