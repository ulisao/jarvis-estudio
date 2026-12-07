"""Señales de Celery → `EstadoTarea`. Nunca rompen la tarea: si la base falla, solo se loguea."""

from __future__ import annotations

import logging
import time

from celery.signals import task_postrun, task_prerun
from django.db.models import F
from django.utils import timezone

log = logging.getLogger(__name__)
_inicios: dict[str, float] = {}


def _nombre(task) -> str:
    return getattr(task, "name", "") or ""


def _guardar(nombre: str, **campos) -> None:
    from .models import EstadoTarea

    try:
        fila, _ = EstadoTarea.objects.get_or_create(nombre=nombre[:200])
        EstadoTarea.objects.filter(pk=fila.pk).update(**campos)
    except Exception:  # la base caída no tiene que tumbar la tarea
        log.exception("sistema: no se pudo guardar el estado de %s", nombre)


@task_prerun.connect
def _al_empezar(task_id=None, task=None, **_):
    nombre = _nombre(task)
    if not nombre or nombre.startswith("celery."):
        return
    _inicios[task_id] = time.monotonic()
    _guardar(nombre, ultimo_inicio=timezone.now(), en_curso=True)


@task_postrun.connect
def _al_terminar(task_id=None, task=None, retval=None, state=None, **_):
    nombre = _nombre(task)
    if not nombre or nombre.startswith("celery."):
        return
    inicio = _inicios.pop(task_id, None)
    campos = {"ultimo_fin": timezone.now(), "en_curso": False, "corridas": F("corridas") + 1}
    if inicio is not None:
        campos["duracion_ms"] = int((time.monotonic() - inicio) * 1000)
    if state == "SUCCESS":
        campos["ultimo_ok"] = timezone.now()
        campos["ultimo_resultado"] = repr(retval)[:300] if retval is not None else ""
    elif state == "FAILURE":
        campos["ultimo_error"] = f"{type(retval).__name__}: {retval}"[:2000]
        campos["ultimo_error_en"] = timezone.now()
        campos["fallas"] = F("fallas") + 1
    _guardar(nombre, **campos)
