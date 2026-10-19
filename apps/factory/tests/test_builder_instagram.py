"""7.F1: el builder inyecta `content["instagram"]` desde `lead.instagram` (no lo decide el modelo)."""

from __future__ import annotations

import copy
import json

import pytest

from apps.factory.builder import TemplateServiceBuilder, load_schema, validation_errors
from apps.factory.tests.test_builder import example, fake_compile
from core.contracts import registry
from core.contracts.fakes import FakeLeadRepository, FakeLLMClient
from core.contracts.types import PlaceData, ServiceKind

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _settings(settings, tmp_path):
    settings.BUILDS_DIR = tmp_path / "builds"
    settings.LANDING_MODO = "plantilla"  # estos tests cubren el flujo de plantilla (8.F1: el default es html)
    registry.reset()
    yield
    registry.reset()


def make(instagram: str, *, content=None):
    repo = FakeLeadRepository()
    lead = repo.upsert_from_place(PlaceData(place_id="p1", nombre="Café Sol", rubro="Cafetería", localidad="Marcos Juárez"))
    repo.leads[lead.id].instagram = instagram
    llm = FakeLLMClient(contents={ServiceKind.LANDING: content or copy.deepcopy(example("landing"))})
    calls = []
    builder = TemplateServiceBuilder(repo=repo, llm=llm, compile_fn=fake_compile(calls), pages_factory=lambda: None)
    d = builder.build(ServiceKind.LANDING, lead.id)
    written = json.loads((calls[0][1] / "content.json").read_text())
    return d, written


def test_inyecta_instagram_del_lead():
    d, content = make("cafe.sol_ok")
    assert content["instagram"] == "cafe.sol_ok" and d.content["instagram"] == "cafe.sol_ok"
    assert validation_errors(content, load_schema(ServiceKind.LANDING)) == []


def test_quita_la_arroba():
    assert make("@cafesol")[1]["instagram"] == "cafesol"


@pytest.mark.parametrize("valor", ["", "con espacio", "x" * 31, "ñandú", "a/b"])
def test_invalido_o_vacio_no_se_inyecta(valor):
    assert "instagram" not in make(valor)[1]


def test_pisa_lo_que_traiga_el_modelo():
    c = copy.deepcopy(example("landing"))
    c["instagram"] = "inventado"
    assert "instagram" not in make("", content=c)[1]
    c["instagram"] = "inventado"
    assert make("real_user", content=c)[1]["instagram"] == "real_user"
