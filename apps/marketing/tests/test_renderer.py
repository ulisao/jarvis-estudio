import httpx
import pytest
import respx

from apps.marketing.renderer import HttpPiezaRenderer
from core.contracts import RenderError, registry

GUION = {"version": 1, "formato": "historia", "es_demo": False, "escenas": [{"componente": "cierre"}]}


@pytest.fixture(autouse=True)
def _cfg(settings):
    settings.MARKETING_RENDER_URL = "http://render:3000"
    settings.MARKETING_RENDER_TIMEOUT_S = 5


@respx.mock
def test_render_ok_devuelve_archivos():
    ruta = respx.post("http://render:3000/render").mock(
        return_value=httpx.Response(200, json={"archivos": ["piezas/1/01.png", "piezas/1/stickers.txt"]})
    )
    assert HttpPiezaRenderer().render(GUION, "piezas/1") == ["piezas/1/01.png", "piezas/1/stickers.txt"]
    import json

    assert json.loads(ruta.calls.last.request.content) == {"guion": GUION, "destino": "piezas/1"}
    assert ruta.calls.last.request.extensions["timeout"]["read"] == 5


@respx.mock
def test_render_400_con_errores():
    respx.post("http://render:3000/render").mock(
        return_value=httpx.Response(400, json={"errores": ["escenas: mal", "otro"]})
    )
    with pytest.raises(RenderError, match="400.*escenas: mal; otro"):
        HttpPiezaRenderer().render(GUION, "x")


@respx.mock
def test_render_429_y_500_texto():
    respx.post("http://render:3000/render").mock(return_value=httpx.Response(500, text="boom"))
    with pytest.raises(RenderError, match="500.*boom"):
        HttpPiezaRenderer().render(GUION, "x")


@respx.mock
def test_render_timeout():
    respx.post("http://render:3000/render").mock(side_effect=httpx.ReadTimeout("t"))
    with pytest.raises(RenderError, match="no respondió"):
        HttpPiezaRenderer().render(GUION, "x")


@respx.mock
def test_render_conexion():
    respx.post("http://render:3000/render").mock(side_effect=httpx.ConnectError("nope"))
    with pytest.raises(RenderError, match="no se pudo conectar"):
        HttpPiezaRenderer().render(GUION, "x")


@respx.mock
def test_render_respuesta_sin_archivos():
    respx.post("http://render:3000/render").mock(return_value=httpx.Response(200, json={"x": 1}))
    with pytest.raises(RenderError, match="archivos"):
        HttpPiezaRenderer().render(GUION, "x")


def test_registrado_como_pieza_renderer(settings):
    settings.JARVIS_PORTS = {"pieza_renderer": "apps.marketing.renderer.HttpPiezaRenderer"}
    registry.reset()  # otro test pudo dejar cacheada la instancia falsa
    assert isinstance(registry.get_pieza_renderer(), HttpPiezaRenderer)
    registry.reset()
