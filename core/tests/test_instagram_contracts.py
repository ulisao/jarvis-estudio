"""Contratos de Fase 5 (5.0): Instagram, perfil de marca, `apify` en costos."""

import pytest

from core.contracts import (
    BrandLLMClient,
    BrandProfile,
    BudgetExceeded,
    ContractError,
    InstagramError,
    InstagramLeadRepository,
    InstagramNotFound,
    InstagramPost,
    InstagramPrivate,
    InstagramProfile,
    InstagramSource,
    InvalidInstagramUsername,
    Lead,
    LeadNotFound,
    LLMClient,
    normalize_instagram_username,
    registry,
)
from core.contracts import conformance as conf
from core.contracts.fakes import FakeInstagramSource, FakeLeadRepository, FakeLLMClient


def _ids(f):
    return f.__name__


@pytest.fixture(autouse=True)
def _reset_registry():
    registry.reset()
    yield
    registry.reset()


# --- normalize_instagram_username -------------------------------------------------


@pytest.mark.parametrize(
    "raw",
    [
        "ferreteria.tornillo",
        "@Ferreteria.Tornillo",
        "  @ferreteria.tornillo  ",
        "https://www.instagram.com/ferreteria.tornillo/",
        "http://instagram.com/Ferreteria.Tornillo",
        "instagram.com/ferreteria.tornillo/?hl=es",
        "www.instagram.com/ferreteria.tornillo#x",
    ],
)
def test_normalize_instagram_username_ok(raw):
    assert normalize_instagram_username(raw) == "ferreteria.tornillo"


@pytest.mark.parametrize(
    "raw",
    ["", "   ", "@", "a b", "con-guion", "ñandu", "x" * 31, "https://instagram.com/p/ABC123/", "a@b"],
)
def test_normalize_instagram_username_invalid(raw):
    with pytest.raises(ContractError):
        normalize_instagram_username(raw)


def test_invalid_username_es_contract_y_value_error():
    assert issubclass(InvalidInstagramUsername, ContractError)
    assert issubclass(InvalidInstagramUsername, ValueError)


def test_normalize_instagram_username_limites():
    assert normalize_instagram_username("a") == "a"
    assert normalize_instagram_username("A" * 30) == "a" * 30
    assert normalize_instagram_username("_._.9") == "_._.9"


# --- Tipos -------------------------------------------------------------------------


def test_lead_tiene_campos_de_instagram():
    lead = Lead(id=1, nombre="X")
    assert lead.instagram == "" and lead.brand_profile == {}
    assert Lead(id=2, nombre="Y").brand_profile is not lead.brand_profile


def test_instagram_dataclasses_defaults():
    post = InstagramPost("https://img/1.jpg")
    assert post.caption == ""
    profile = InstagramProfile("ferreteria")
    assert (profile.bio, profile.seguidores, profile.posts) == ("", None, [])
    assert InstagramProfile("a").posts is not profile.posts


def test_brand_profile_roundtrip():
    perfil = BrandProfile(
        paleta=["#aabbcc", "#112233"],
        estilo_fotos="fotos de producto",
        tono="cercano",
        destacados=["herramientas"],
        palabras_clave=["ferretería", "hogar"],
    )
    assert perfil.paleta == ["#AABBCC", "#112233"]  # se normaliza a mayúsculas
    data = perfil.to_dict()
    assert data == {
        "paleta": ["#AABBCC", "#112233"],
        "estilo_fotos": "fotos de producto",
        "tono": "cercano",
        "destacados": ["herramientas"],
        "palabras_clave": ["ferretería", "hogar"],
    }
    assert BrandProfile.from_dict(data) == perfil
    data["paleta"].append("#000000")  # to_dict devuelve copias
    assert len(perfil.paleta) == 2


@pytest.mark.parametrize("bad", ["rojo", "#FFF", "#GGGGGG", "112233", 5])
def test_brand_profile_rechaza_colores_invalidos(bad):
    with pytest.raises(ValueError):
        BrandProfile(paleta=[bad], estilo_fotos="", tono="", destacados=[], palabras_clave=[])


def test_brand_profile_from_dict_tolerante_y_valida():
    perfil = BrandProfile.from_dict({"tono": "formal", "extra": 1})
    assert perfil.tono == "formal" and perfil.paleta == [] and perfil.palabras_clave == []
    with pytest.raises(ValueError):
        BrandProfile.from_dict({"paleta": ["rojo"]})


# --- Errores y puertos -----------------------------------------------------------------


def test_errores_de_instagram():
    assert issubclass(InstagramError, ContractError)
    assert issubclass(InstagramNotFound, InstagramError)
    assert issubclass(InstagramPrivate, InstagramError)
    assert not issubclass(BudgetExceeded, InstagramError)


def test_fakes_cumplen_protocols():
    assert isinstance(FakeInstagramSource(), InstagramSource)
    assert isinstance(FakeLLMClient(), LLMClient)
    assert isinstance(FakeLLMClient(), BrandLLMClient)
    assert isinstance(FakeLeadRepository(), InstagramLeadRepository)
    # Las extensiones son subtipos: lo que cumple la extensión cumple la base.
    assert issubclass(BrandLLMClient, LLMClient)


# --- LeadRepository (fake) -----------------------------------------------------------------


@pytest.mark.parametrize("check", conf.LEAD_REPOSITORY_INSTAGRAM_CHECKS, ids=_ids)
def test_fake_lead_repository_instagram(check):
    check(FakeLeadRepository())


def test_fake_repo_devuelve_copia_del_brand_profile():
    repo = FakeLeadRepository()
    lead = repo.create_manual("X")
    perfil = BrandProfile(["#000000"], "a", "b", [], [])
    saved = repo.save_brand_profile(lead.id, perfil)
    saved.brand_profile["tono"] = "mutado"
    assert repo.get(lead.id).brand_profile["tono"] == "b"


def test_fake_repo_save_brand_profile_lead_inexistente():
    with pytest.raises(LeadNotFound):
        FakeLeadRepository().save_brand_profile(99, BrandProfile([], "", "", [], []))


# --- LLMClient.analyze_brand (fake) ------------------------------------------------------------


@pytest.mark.parametrize("check", conf.LLM_BRAND_CHECKS, ids=_ids)
def test_fake_llm_brand(check):
    check(FakeLLMClient())


def test_fake_llm_analyze_brand_determinista_y_registra():
    llm = FakeLLMClient()
    ctx = {"nombre": "Ferretería", "rubro": "ferretería"}
    a = llm.analyze_brand(ctx, [b"1", b"2"])
    b = llm.analyze_brand(ctx, [b"1", b"2"])
    assert a == b
    assert llm.calls[-1][0] == "analyze_brand"
    assert llm.calls[-1][1]["n_imagenes"] == 2 and llm.calls[-1][1]["lead_context"] == ctx


def test_fake_llm_analyze_brand_presupuesto_y_preset():
    with pytest.raises(BudgetExceeded):
        FakeLLMClient(budget_exceeded=True).analyze_brand({}, [])
    preset = BrandProfile(["#123456"], "x", "y", ["z"], ["k"])
    assert FakeLLMClient(brand=preset).analyze_brand({}, [b"1"]) == preset


# --- InstagramSource (fake) --------------------------------------------------------------------------


def _source() -> FakeInstagramSource:
    return FakeInstagramSource(
        profiles={
            "ferreteria.tornillo": InstagramProfile(
                "ferreteria.tornillo",
                bio="Herramientas",
                seguidores=1200,
                posts=[InstagramPost(f"https://img/{i}.jpg", f"post {i}") for i in range(12)],
            )
        },
        private={"privado"},
    )


def test_fake_instagram_roundtrip_y_calls():
    src = _source()
    conf.check_instagram_roundtrip(src, "ferreteria.tornillo")
    assert [c[0] for c in src.calls] == ["fetch", "download_images", "download_images"]


def test_fake_instagram_privado_y_no_encontrado():
    src = _source()
    conf.check_instagram_private(src, "privado")
    for check in conf.INSTAGRAM_SOURCE_CHECKS:
        check(src)


def test_fake_instagram_normaliza_usuario():
    assert _source().fetch("@Ferreteria.Tornillo").usuario == "ferreteria.tornillo"


def test_fake_instagram_usuario_invalido():
    with pytest.raises(ContractError):
        _source().fetch("con espacios")


def test_fake_instagram_devuelve_copias():
    src = _source()
    p = src.fetch("ferreteria.tornillo")
    p.posts.clear()
    assert len(src.fetch("ferreteria.tornillo").posts) == 12


def test_fake_instagram_presupuesto():
    src = _source()
    src.budget_exceeded = True
    with pytest.raises(BudgetExceeded):
        src.fetch("ferreteria.tornillo")
    with pytest.raises(BudgetExceeded):
        src.download_images(InstagramProfile("x", posts=[InstagramPost("u")]))


def test_fake_instagram_max_images():
    src = _source()
    profile = src.fetch("ferreteria.tornillo")
    assert len(src.download_images(profile)) == 9
    assert len(src.download_images(profile, max_images=3)) == 3
    assert src.download_images(profile, max_images=0) == []


# --- Registro ------------------------------------------------------------------------------------------


def test_registry_instagram_source_cae_al_fake():
    src = registry.get_instagram_source()
    assert isinstance(src, FakeInstagramSource)
    assert registry.get_instagram_source() is src
    assert registry.is_fake("instagram_source")
    mine = FakeInstagramSource()
    with registry.override("instagram_source", mine):
        assert registry.get_instagram_source() is mine


# --- Costos ---------------------------------------------------------------------------------------------


def test_costs_apify():
    from decimal import Decimal

    from core import costs

    assert "apify" in costs.PROVIDER_KEYS and "apify" in costs.BASE_PROVIDERS
    assert costs.limit_for("apify") == costs.limit_for("google_places") == Decimal("9.000000")
    assert costs.limit_for("anthropic:haiku") == Decimal("10.000000")


@pytest.mark.django_db
def test_costs_apify_track_y_allow():
    from decimal import Decimal

    from core import costs

    costs.track("apify", "instagram scrape", "8.95")
    assert costs.month_by_provider()["apify"] == Decimal("8.95")
    assert costs.allow("apify", "0.01")
    assert not costs.allow("apify", "0.05")


def test_settings_apify_token(settings):
    assert settings.APIFY_TOKEN == ""
