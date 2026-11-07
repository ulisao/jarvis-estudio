"""IdeasPropuestas, validar_idea y proponer_ideas (T1)."""

import pytest

from core.contracts import BudgetExceeded, IdeasPropuestas
from core.contracts import conformance as conf
from core.contracts.fakes import FakeLLMClient
from core.contracts.ideas import validar_idea


def idea(**kw):
    base = {
        "idea": "Cinco señales de que tu negocio necesita web", "pilar": "educacion", "formato": "carrusel",
        "objetivo": "utilidad", "tema": "senales-web", "por_que": "Explota lo que mejor rinde: guardados.",
    }
    base.update(kw)
    return base


def test_idea_valida():
    assert validar_idea(idea()) == []


@pytest.mark.parametrize("campo,valor,frag", [
    ("idea", "x" * 121, "idea"),
    ("idea", "", "idea"),
    ("pilar", "humor", "pilar"),
    ("formato", "tiktok", "formato"),
    ("objetivo", "viral", "objetivo"),
    ("tema", "x" * 41, "tema"),
    ("tema", "", "tema"),
    ("por_que", "x" * 201, "por_que"),
])
def test_idea_invalida(campo, valor, frag):
    errores = validar_idea(idea(**{campo: valor}))
    assert errores and any(frag in e for e in errores)


def test_idea_historia_formato_ok_y_faltantes_y_extras():
    assert validar_idea(idea(formato="historia")) == []
    d = idea()
    del d["tema"]
    assert any("tema" in e for e in validar_idea(d))
    assert any("extra" in e for e in validar_idea(idea(extra=1)))
    assert validar_idea("no es dict")


def test_ideas_propuestas_defaults():
    p = IdeasPropuestas(ideas=[])
    assert p.model == "haiku" and p.usd == 0.0


def test_fake_default_devuelve_cantidad_valida_y_registra():
    llm = FakeLLMClient()
    out = llm.proponer_ideas({"piezas": []}, cantidad=3)
    assert isinstance(out, IdeasPropuestas) and len(out.ideas) == 3
    assert all(validar_idea(i) == [] for i in out.ideas)
    assert len({i["idea"] for i in out.ideas}) == 3
    name, payload = llm.calls[-1]
    assert name == "proponer_ideas"
    assert payload["cantidad"] == 3 and payload["model"] == "haiku" and payload["contexto"] == {"piezas": []}


def test_fake_ideas_configuradas_y_usd():
    ideas = [idea(), idea(idea="Otra")]
    llm = FakeLLMClient(ideas=ideas, ideas_usd=0.01)
    out = llm.proponer_ideas({})
    assert out.ideas == ideas and out.usd == 0.01
    out.ideas.clear()
    assert len(llm.proponer_ideas({}).ideas) == 2  # copia, no aliasing


def test_fake_ideas_sin_presupuesto():
    with pytest.raises(BudgetExceeded):
        FakeLLMClient(ideas_budget_exceeded=True).proponer_ideas({})
    with pytest.raises(BudgetExceeded):
        FakeLLMClient(budget_exceeded=True).proponer_ideas({})


def test_fake_pasa_conformidad():
    conf.check_llm_proponer_ideas(FakeLLMClient())
    assert conf.check_llm_proponer_ideas in conf.LLM_CLIENT_CHECKS


def test_setting_ideas_por_semana(settings):
    assert settings.MARKETING_IDEAS_POR_SEMANA == 5
