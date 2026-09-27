"""Handlers del bot. Cada módulo de este paquete se importa solo (`autodiscover`,
llamado desde `BotConfig.ready`) y registra sus comandos/callbacks en
`apps.bot.router.router`. Para agregar comandos: crear `handlers/<tema>.py`; no hace
falta tocar este archivo (evita conflictos entre tareas en paralelo)."""

from __future__ import annotations

import importlib
import pkgutil


def autodiscover() -> None:
    for mod in pkgutil.iter_modules(__path__):
        if not mod.name.startswith("_"):
            importlib.import_module(f"{__name__}.{mod.name}")
