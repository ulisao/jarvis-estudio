"""Límites de tiempo de Celery: ninguna tarea cuelga un worker para siempre (blindaje 2026-10-28)."""

import pytest
from django.conf import settings


def test_limites_globales():
    assert settings.CELERY_TASK_SOFT_TIME_LIMIT == 300
    assert settings.CELERY_TASK_TIME_LIMIT == 360


@pytest.mark.parametrize(
    "modulo, nombre, soft",
    [
        ("apps.consultas.tasks", "procesar_consulta", 900),  # Sonnet con 16000 tokens, sin streaming
        ("apps.leads.tasks", "prospect_weekly", 9000),  # Apify (hasta 20 min) + chequeo de webs
        ("apps.leads.tasks", "enriquecer_instagram", 600),  # Google + perfil + 7 imágenes + web nueva
        ("apps.bot.tasks", "analyze_instagram", 900),
        ("apps.bot.tasks", "build_and_report", 1500),
        ("apps.factory.tasks", "build_deliverable", 1500),
    ],
)
def test_tareas_largas_tienen_su_propio_limite(modulo, nombre, soft):
    import importlib

    task = getattr(importlib.import_module(modulo), nombre)
    assert task.soft_time_limit == soft
    assert task.time_limit > task.soft_time_limit
