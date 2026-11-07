from django.apps import AppConfig


class ArchivosConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.archivos"
    label = "archivos"

    def ready(self):
        from . import signals

        signals.conectar()
