import json
from pathlib import Path

import pytest
import respx
from django.core.cache import cache

from apps.estudio.models import PiezaContenido
from core.contracts import registry
from core.contracts.fakes import FakeLLMClient, FakeNotifier, FakePiezaRenderer

EJEMPLOS = Path(__file__).resolve().parents[1] / "remotion" / "ejemplos"


def ejemplo(nombre):
    return json.loads((EJEMPLOS / f"{nombre}.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _limpio():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def activo(settings, tmp_path):
    settings.MARKETING_ACTIVO = True
    settings.MARKETING_TOPE_MENSUAL_USD = 3
    settings.MARKETING_IDEAS_POR_SEMANA = 5
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings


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
def renderer(activo):
    fake = FakePiezaRenderer()  # escribe en settings.MEDIA_ROOT
    with registry.override("pieza_renderer", fake):
        yield fake


def crear_pieza(idea="Idea de prueba", **kw):
    datos = dict(estado="idea", formato="carrusel", pilar="educacion", objetivo="utilidad", tema="tema x")
    datos.update(kw)
    return PiezaContenido.objects.create(idea=idea, **datos)


@pytest.fixture
def rx():
    """Router de respx sin exigir que se usen todas las rutas (HTTP externo siempre mockeado)."""
    with respx.mock(assert_all_called=False) as router:
        yield router
