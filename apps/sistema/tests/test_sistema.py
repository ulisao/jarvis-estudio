"""Pantalla Sistema: señales de Celery → EstadoTarea, estados (ok, error, atrasada, nunca)."""

from datetime import timedelta

import pytest
from celery import shared_task
from celery.schedules import crontab
from django.urls import reverse
from django.utils import timezone

from apps.panel.views_sistema import filas_tareas, intervalo
from apps.sistema.models import EstadoTarea

pytestmark = pytest.mark.django_db


@shared_task(name="apps.sistema.tests.tarea_ok")
def tarea_ok():
    return {"hechos": 3}


@shared_task(name="apps.sistema.tests.tarea_rota")
def tarea_rota():
    raise ValueError("sin token")


def test_una_tarea_que_anda_queda_registrada():
    tarea_ok.delay()
    e = EstadoTarea.objects.get(nombre="apps.sistema.tests.tarea_ok")
    assert e.corridas == 1 and e.ultimo_ok and not e.en_curso
    assert "hechos" in e.ultimo_resultado and not e.fallo_ultima


def test_una_tarea_que_falla_guarda_el_error():
    tarea_rota.apply(throw=False)
    e = EstadoTarea.objects.get(nombre="apps.sistema.tests.tarea_rota")
    assert e.fallas == 1 and "sin token" in e.ultimo_error and e.fallo_ultima


def test_intervalos_de_la_beat():
    assert intervalo(crontab(hour=6, minute=0, day_of_week="mon")) == timedelta(days=7)
    assert intervalo(crontab(hour=3, minute=50)) == timedelta(days=1)
    assert intervalo(crontab(minute="*/15")) == timedelta(minutes=15)
    assert intervalo(crontab(minute="5,35")) == timedelta(minutes=30)
    assert intervalo(crontab(hour=7, minute=30, day_of_week="mon-fri")) == timedelta(days=3)  # viernes → lunes


def test_estados(settings):
    settings.CELERY_BEAT_SCHEDULE = {
        "a": {"task": "x.ok", "schedule": crontab(hour=3, minute=0)},
        "b": {"task": "x.error", "schedule": crontab(hour=3, minute=0)},
        "c": {"task": "x.vieja", "schedule": crontab(hour=3, minute=0)},
        "d": {"task": "x.nunca", "schedule": crontab(hour=3, minute=0)},
    }
    ahora = timezone.now()
    EstadoTarea.objects.create(nombre="x.ok", ultimo_ok=ahora - timedelta(hours=5))
    EstadoTarea.objects.create(nombre="x.error", ultimo_ok=ahora - timedelta(days=2), ultimo_error="boom",
                               ultimo_error_en=ahora - timedelta(hours=1))
    EstadoTarea.objects.create(nombre="x.vieja", ultimo_ok=ahora - timedelta(days=3))
    estados = {f["tarea"]: f["estado"] for f in filas_tareas(ahora)}
    assert estados == {"x.ok": "ok", "x.error": "error", "x.vieja": "atrasada", "x.nunca": "nunca"}


def test_pantalla_sistema(staff_client, settings):
    settings.CELERY_BEAT_SCHEDULE = {"b": {"task": "x.error", "schedule": crontab(hour=3, minute=0)}}
    EstadoTarea.objects.create(nombre="x.error", ultimo_error="ValueError: sin token", ultimo_error_en=timezone.now())
    html = staff_client.get(reverse("panel:sistema")).content.decode()
    assert "sin token" in html and "Hay cosas" in html and "Interruptores" in html


def test_sistema_requiere_staff(client):
    assert client.get(reverse("panel:sistema")).status_code == 302
