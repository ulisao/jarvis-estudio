"""Contratos de Fase 6 (6.0): `BrandProfile.fotos_utiles` y `InstagramPhotoStore`."""

import pytest

from core.contracts import BrandProfile, InstagramPhotoStore, registry
from core.contracts import conformance as conf
from core.contracts.fakes import FakeInstagramPhotoStore


@pytest.fixture(autouse=True)
def _reset_registry():
    registry.reset()
    yield
    registry.reset()


# --- BrandProfile.fotos_utiles ---------------------------------------------------


def test_fotos_utiles_default_y_to_dict():
    perfil = BrandProfile()
    assert perfil.fotos_utiles == []
    assert perfil.to_dict()["fotos_utiles"] == []
    assert BrandProfile().fotos_utiles is not perfil.fotos_utiles


def test_fotos_utiles_roundtrip_y_copia():
    perfil = BrandProfile(fotos_utiles=[0, 3, 5])
    data = perfil.to_dict()
    assert data["fotos_utiles"] == [0, 3, 5]
    assert BrandProfile.from_dict(data) == perfil
    data["fotos_utiles"].append(9)
    assert perfil.fotos_utiles == [0, 3, 5]


def test_perfil_viejo_sin_fotos_utiles_sigue_andando():
    viejo = {"paleta": ["#112233"], "estilo_fotos": "x", "tono": "y", "destacados": [], "palabras_clave": []}
    assert BrandProfile.from_dict(viejo).fotos_utiles == []


def test_fotos_utiles_se_normaliza():
    # duplicados fuera (orden de aparición), strings numéricos y floats enteros aceptados
    assert BrandProfile(fotos_utiles=[2, 0, 2, "1", 3.0]).fotos_utiles == [2, 0, 1, 3]


@pytest.mark.parametrize("bad", [[-1], ["a"], [True], [1.5], None, 3, "12", [None]])
def test_fotos_utiles_invalidas(bad):
    with pytest.raises(ValueError):
        BrandProfile(fotos_utiles=bad)


def test_conformidad_brand_profile():
    conf.check_brand_profile_fotos_utiles()


# --- InstagramPhotoStore (fake) ----------------------------------------------------


@pytest.mark.parametrize("check", conf.INSTAGRAM_PHOTO_STORE_CHECKS, ids=lambda f: f.__name__)
def test_fake_photo_store(check):
    check(FakeInstagramPhotoStore())


def test_fake_cumple_protocol_y_registro():
    assert isinstance(FakeInstagramPhotoStore(), InstagramPhotoStore)
    store = registry.get_instagram_photo_store()
    assert isinstance(store, FakeInstagramPhotoStore) and registry.is_fake("instagram_photo_store")
    assert registry.get_instagram_photo_store() is store


def test_fake_rutas_son_str_y_distintas_por_lead():
    store = FakeInstagramPhotoStore()
    rel = store.save_instagram_photos(1, [b"a"])
    other = store.save_instagram_photos(2, [b"a"])
    assert rel != other and all(isinstance(p, str) for p in rel + other)
