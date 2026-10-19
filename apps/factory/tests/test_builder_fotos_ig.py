"""6.F3: el builder arma `galeria` con las fotos de Instagram del lead (`fotos_utiles`)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from apps.factory.builder import TemplateServiceBuilder, load_schema, validation_errors
from apps.factory.tests.test_builder import example, fake_compile
from core.contracts import registry
from core.contracts.fakes import FakeLeadRepository, FakeLLMClient
from core.contracts.types import BrandProfile, PlaceData, ServiceKind

pytestmark = pytest.mark.django_db


class DiskPhotoStore:
    """`InstagramPhotoStore` con archivos reales en un tmp (`NN.<ext>`)."""

    def __init__(self, root: Path, names: list[str]):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.names = names
        for n in names:
            (root / n).write_bytes(b"img-" + n.encode())

    def save_instagram_photos(self, lead_id, images):  # pragma: no cover - no se usa
        raise NotImplementedError

    def instagram_photos(self, lead_id):
        return [str(self.root / n) for n in sorted(self.names)]


class BoomStore:
    def save_instagram_photos(self, lead_id, images):  # pragma: no cover
        raise NotImplementedError

    def instagram_photos(self, lead_id):
        raise OSError("disco")


@pytest.fixture(autouse=True)
def _settings(settings, tmp_path):
    settings.BUILDS_DIR = tmp_path / "builds"
    settings.LANDING_MODO = "plantilla"  # estos tests cubren el flujo de plantilla (8.F1: el default es html)
    settings.LANDING_USAR_FOTOS_IG = True
    registry.reset()
    yield
    registry.reset()


def sin_galeria_base():
    c = copy.deepcopy(example("landing"))
    c.pop("galeria", None)
    return c


def make(fotos_utiles, names, tmp_path, *, profile=True, content=None, store=None):
    repo = FakeLeadRepository()
    lead = repo.upsert_from_place(
        PlaceData(place_id="p1", nombre="Café Sol", rubro="Cafetería", localidad="Marcos Juárez")
    )
    if profile:
        repo.save_brand_profile(lead.id, BrandProfile(paleta=["#112233", "#445566"], fotos_utiles=fotos_utiles))
    store = store or DiskPhotoStore(tmp_path / "media", names)
    llm = FakeLLMClient(contents={ServiceKind.LANDING: content or example("landing")})
    calls = []
    builder = TemplateServiceBuilder(repo=repo, llm=llm, compile_fn=fake_compile(calls), pages_factory=lambda: None)
    with registry.override("instagram_photo_store", store):
        d = builder.build(ServiceKind.LANDING, lead.id)
    build_dir = calls[0][1]
    content_json = json.loads((build_dir / "content.json").read_text())
    return d, build_dir, content_json


def test_mapea_por_nn_en_orden_de_fotos_utiles_y_copia(tmp_path):
    d, bdir, content = make([3, 0, 2], ["00.jpg", "01.jpg", "02.png", "03.webp"], tmp_path)

    assert [g["src"] for g in content["galeria"]] == ["/fotos/ig/03.webp", "/fotos/ig/00.jpg", "/fotos/ig/02.png"]
    assert all(g["alt"] == "Foto de Café Sol" for g in content["galeria"])
    for name in ("03.webp", "00.jpg", "02.png"):
        assert (bdir / "public" / "fotos" / "ig" / name).read_bytes() == b"img-" + name.encode()
    assert not (bdir / "public" / "fotos" / "ig" / "01.jpg").exists()
    assert d.content["galeria"] == content["galeria"]  # el Deliverable refleja lo usado
    assert validation_errors(content, load_schema(ServiceKind.LANDING)) == []


def test_huecos_se_saltean(tmp_path):
    _, _, content = make([1, 2, 4], ["00.jpg", "02.jpg", "04.jpg"], tmp_path)
    assert [g["src"] for g in content["galeria"]] == ["/fotos/ig/02.jpg", "/fotos/ig/04.jpg"]


def test_maximo_seis(tmp_path):
    names = [f"{i:02d}.jpg" for i in range(9)]
    _, _, content = make(list(range(8)), names, tmp_path)
    assert len(content["galeria"]) == 6


def assert_sin_galeria(d, bdir, content):
    assert "galeria" not in content and "galeria" not in d.content
    assert not (bdir / "public" / "fotos" / "ig").exists()


def test_setting_false_no_arma_galeria(tmp_path, settings):
    settings.LANDING_USAR_FOTOS_IG = False
    assert_sin_galeria(*make([0, 1], ["00.jpg", "01.jpg"], tmp_path, content=sin_galeria_base()))


def test_sin_fotos_utiles_no_arma_galeria(tmp_path):
    assert_sin_galeria(*make([], ["00.jpg"], tmp_path, content=sin_galeria_base()))


def test_sin_brand_profile_no_arma_galeria(tmp_path):
    assert_sin_galeria(*make([], ["00.jpg"], tmp_path, profile=False, content=sin_galeria_base()))


def test_archivos_faltantes_no_rompen(tmp_path):
    assert_sin_galeria(*make([0, 5], [], tmp_path, content=sin_galeria_base()))


def test_algunos_faltantes_usa_los_que_hay(tmp_path):
    _, _, content = make([5, 1], ["01.jpg"], tmp_path)
    assert [g["src"] for g in content["galeria"]] == ["/fotos/ig/01.jpg"]


def test_store_que_falla_no_rompe(tmp_path):
    assert_sin_galeria(*make([0], [], tmp_path, content=sin_galeria_base(), store=BoomStore()))


def test_campos_completar_lista_lo_omitido_por_modo_limpio(tmp_path):
    content = sin_galeria_base()
    content["textos"]["whatsapp_mensaje"] = "[COMPLETAR]"
    d, _, _ = make([0], ["00.jpg"], tmp_path, content=content)
    assert d.campos_completar == ["textos.whatsapp_mensaje"]
