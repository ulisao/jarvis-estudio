"""R6: salud profunda, avisos de tareas que fallan y latido a un monitor externo."""

import httpx
import pytest
import respx
from django.core.cache import cache

from core.contracts import registry
from core.contracts.fakes import FakeNotifier


@pytest.fixture
def notifier():
    cache.clear()
    fake = FakeNotifier()
    with registry.override("notifier", fake):
        yield fake
    cache.clear()


# --- /healthz?deep=1 --------------------------------------------------------------------


@pytest.mark.django_db
def test_healthz_profundo_mira_la_base_y_redis(client):
    resp = client.get("/healthz?deep=1")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "db": "ok", "cache": "ok"}


@pytest.mark.django_db
def test_healthz_profundo_con_la_base_caida_da_503_sin_detalles(client, monkeypatch):
    from core import views

    def caida():
        raise RuntimeError("connection refused 10.0.0.5")

    monkeypatch.setattr(views, "_probar_base", caida)
    resp = client.get("/healthz?deep=1")
    assert resp.status_code == 503
    assert resp.json() == {"status": "error", "db": "error", "cache": "ok"}
    assert "10.0.0.5" not in resp.content.decode()


# --- avisos de tareas que fallan ---------------------------------------------------------


def test_una_tarea_que_falla_avisa_una_vez_por_hora(notifier):
    from core.alertas import tarea_fallida

    class Tarea:
        name = "apps.leads.tasks.prospect_weekly"

    tarea_fallida(sender=Tarea(), exception=RuntimeError("x"))
    tarea_fallida(sender=Tarea(), exception=RuntimeError("x"))
    assert len(notifier.sent) == 1
    assert "apps.leads.tasks.prospect_weekly" in notifier.sent[0].text and "RuntimeError" in notifier.sent[0].text


def test_el_aviso_no_rompe_si_telegram_falla(notifier):
    from core.alertas import avisar

    class Roto(FakeNotifier):
        def send(self, text, buttons=None):
            raise RuntimeError("telegram caído")

    with registry.override("notifier", Roto()):
        assert avisar("x", "hola") is False


def test_el_aviso_esta_conectado_a_task_failure():
    from celery.signals import task_failure

    from core import alertas

    assert any(r() is alertas.tarea_fallida for _, r in task_failure.receivers if callable(r))


# --- latido ---------------------------------------------------------------------------------


@pytest.mark.django_db
def test_latido_avisa_al_monitor(settings):
    from core.tasks import ping_healthcheck

    settings.HEALTHCHECK_PING_URL = "https://hc.example/abc"
    with respx.mock(assert_all_mocked=True) as mock:
        ok = mock.get("https://hc.example/abc").mock(return_value=httpx.Response(200))
        assert ping_healthcheck() is True
    assert ok.called


@pytest.mark.django_db
def test_latido_con_la_base_caida_avisa_fail(settings, monkeypatch):
    from core import tasks

    monkeypatch.setattr(tasks, "_base_ok", lambda: False)
    settings.HEALTHCHECK_PING_URL = "https://hc.example/abc"
    with respx.mock(assert_all_mocked=True) as mock:
        fail = mock.get("https://hc.example/abc/fail").mock(return_value=httpx.Response(200))
        assert tasks.ping_healthcheck() is False
    assert fail.called


def test_sin_url_no_hace_nada(settings):
    from core.tasks import ping_healthcheck

    settings.HEALTHCHECK_PING_URL = ""
    assert ping_healthcheck() is False


def test_el_latido_esta_en_beat(settings):
    assert settings.CELERY_BEAT_SCHEDULE["ping_healthcheck"]["task"] == "core.tasks.ping_healthcheck"
