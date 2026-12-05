"""Contratos de la Fase 12 (12.0): guion y render."""

import httpx
import pytest
import respx

from core.contracts import BudgetExceeded, PiezaRenderer, RenderError, registry
from core.contracts import conformance as conf
from core.contracts.fakes import FakeLLMClient, FakePiezaRenderer
from core.contracts.guion import validar_guion


def test_fake_guion_default_valido_registra_y_repite_el_ultimo():
    llm = FakeLLMClient()
    out = llm.generate_guion({"idea": "x"}, {"assets": []}, feedback="más corto", previous_error="e")
    assert validar_guion(out.data) == [] and out.model == "sonnet" and out.usd == 0.0
    name, kw = llm.calls[-1]
    assert name == "generate_guion"
    assert kw["pieza"] == {"idea": "x"} and kw["contexto"] == {"assets": []}
    assert kw["feedback"] == "más corto" and kw["previous_error"] == "e"
    a, b = {"v": 1}, {"v": 2}
    llm = FakeLLMClient(guiones=[a, b], guion_usd=0.03)
    assert [llm.generate_guion({}, {}).data for _ in range(3)] == [a, b, b]
    assert llm.generate_guion({}, {}).usd == 0.03


def test_fake_guion_sin_presupuesto():
    with pytest.raises(BudgetExceeded):
        FakeLLMClient(guion_budget_exceeded=True).generate_guion({}, {})
    with pytest.raises(BudgetExceeded):
        FakeLLMClient(budget_exceeded=True).generate_guion({}, {})


def test_fake_llm_pasa_conformidad_de_guion():
    conf.check_llm_generate_guion(FakeLLMClient())
    assert conf.check_llm_generate_guion in conf.LLM_CLIENT_CHECKS


def test_fake_renderer_carrusel_y_reel(tmp_path):
    r = FakePiezaRenderer(media_root=tmp_path)
    for check in conf.PIEZA_RENDERER_CHECKS:
        check(r)
    assert (tmp_path / "marketing" / "piezas" / "conf-1" / "01.png").exists()
    assert r.render({"formato": "reel", "escenas": []}, "x/1") == ["x/1/reel.mp4"]
    assert (tmp_path / "x" / "1" / "reel.mp4").read_bytes() == b""


def test_fake_renderer_puede_fallar(tmp_path):
    with pytest.raises(RenderError):
        FakePiezaRenderer(media_root=tmp_path, fail=True).render({}, "x")


def test_registry_pieza_renderer(settings):
    assert isinstance(registry.get_pieza_renderer(), PiezaRenderer) and registry.is_fake("pieza_renderer")
    settings.JARVIS_PORTS = {"pieza_renderer": "apps.marketing.renderer.HttpPiezaRenderer"}
    registry.reset()
    try:
        renderer = registry.get_pieza_renderer()
        assert type(renderer).__name__ == "HttpPiezaRenderer"
        with respx.mock:
            respx.post(url__regex=r".*/render$").mock(return_value=httpx.Response(500))
            with pytest.raises(RenderError):
                renderer.render({}, "x")
    finally:
        registry.reset()


def test_validar_idea_rechaza_reel_y_minimal_ideas_no_lo_usa():
    from core.contracts.fakes import minimal_ideas
    from core.contracts.ideas import FORMATOS, validar_idea

    assert FORMATOS == ("carrusel", "historia")
    ideas = minimal_ideas(6)
    assert all(validar_idea(i) == [] for i in ideas) and {i["formato"] for i in ideas} == {"carrusel", "historia"}
    assert validar_idea({**ideas[0], "formato": "reel"}) == ["formato: valor no permitido (válidos: carrusel, historia)"]
