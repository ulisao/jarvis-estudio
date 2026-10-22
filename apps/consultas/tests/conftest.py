import pytest
from django.core.cache import cache

from core.contracts import registry
from core.contracts.fakes import FakeLLMClient, FakeNotifier, FakeWorkPlanWriter


@pytest.fixture(autouse=True)
def _limpio():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def notifier():
    fake = FakeNotifier()
    with registry.override("notifier", fake):
        yield fake


@pytest.fixture
def llm():
    fake = FakeLLMClient()
    with registry.override("llm_client", fake):
        yield fake


@pytest.fixture
def writer():
    fake = FakeWorkPlanWriter()
    with registry.override("work_plan_writer", fake):
        yield fake


@pytest.fixture
def payload():
    return {
        "nombre": "Ana",
        "negocio": "Panadería Sol",
        "necesidad": "web",
        "detalle": "Quiero una web con catálogo",
        "contacto": "+54 9 3472 555555",
        "horario": "tardes",
        "canal": "whatsapp",
        "pagina": "/",
        "creado": "2026-10-21T12:00:00Z",
    }
