"""Tarea Celery del lenguaje natural (4.T3): idempotente, avisa errores, no reintenta."""

import json
from unittest import mock

import pytest

from apps.bot import tasks
from core.contracts import registry
from core.contracts.fakes import FakeLLMClient, FakePersonalContext

from .conftest import OWNER

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("tg_settings")]


@pytest.fixture(autouse=True)
def clear_cache():
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def llm():
    c = FakeLLMClient()
    with registry.override("llm_client", c):
        yield c


@pytest.fixture
def personal():
    p = FakePersonalContext()
    with registry.override("personal_context", p), registry.override("personal_writer", p):
        yield p


def texts(tg_api):
    return [json.loads(c.request.content)["text"] for c in tg_api.calls]


def test_clasifica_y_responde(tg_api, llm, personal):
    llm.responses = [json.dumps({"intencion": "idea", "titulo": "Landing", "fecha": None})]
    tasks.process_natural_text(10, int(OWNER), 5, "se me ocurrió una landing")
    assert len(personal.created) == 1
    assert "Anotado en Ideas" in texts(tg_api)[-1]


def test_idempotente_por_update_id(tg_api, llm, personal):
    llm.responses = [json.dumps({"intencion": "idea", "titulo": "Landing", "fecha": None})] * 2
    tasks.process_natural_text(11, int(OWNER), 5, "una idea")
    tasks.process_natural_text(11, int(OWNER), 5, "una idea")
    assert len(llm.calls) == 1 and len(personal.created) == 1
    assert tg_api.calls.call_count == 1


def test_error_inesperado_avisa_sin_reintentar(tg_api, llm):
    with mock.patch("apps.bot.router.router.dispatch", side_effect=RuntimeError("boom")):
        tasks.process_natural_text(12, int(OWNER), 5, "hola")  # no lanza
    assert "No pude procesar" in texts(tg_api)[-1]
    tasks.process_natural_text(12, int(OWNER), 5, "hola")  # reentrega: no se reprocesa
    assert tg_api.calls.call_count == 1


def test_error_del_llm_responde_aviso_y_no_reintenta(tg_api, llm, personal):
    llm.responses = []  # el fake falla
    tasks.process_natural_text(13, int(OWNER), 5, "hola")
    assert tg_api.calls.call_count == 1
    assert len(llm.calls) <= 1


def test_task_sin_autoretry():
    assert not getattr(tasks.process_natural_text, "autoretry_for", None)
