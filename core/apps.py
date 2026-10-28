from django.apps import AppConfig


class CoreConfig(AppConfig):
    """`core` como app: registra los chequeos de configuración y las señales del login."""

    name = "core"
    label = "core"
    verbose_name = "Núcleo"

    def ready(self) -> None:
        from . import checks, middleware  # noqa: F401  (registran checks y señales)
