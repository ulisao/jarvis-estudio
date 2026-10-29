from django.apps import AppConfig


class CoreConfig(AppConfig):
    """`core` como app: registra los chequeos de configuración, las señales del login y los avisos
    de tareas que fallan (`core.alertas`)."""

    name = "core"
    label = "core"
    verbose_name = "Núcleo"

    def ready(self) -> None:
        from . import alertas, checks, middleware  # noqa: F401  (registran checks y señales)
