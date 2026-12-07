from django.apps import AppConfig


class SistemaConfig(AppConfig):
    name = "apps.sistema"
    label = "sistema"
    verbose_name = "Sistema"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from . import senales  # noqa: F401  (conecta las señales de Celery)
