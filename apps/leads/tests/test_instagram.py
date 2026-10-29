import io
import json
import logging
import re
from pathlib import Path

import httpx
import pytest
import respx

from core import costs
from core.contracts import BudgetExceeded, conformance
from core.contracts.ports import (
    InstagramError,
    InstagramNotFound,
    InstagramPrivate,
    InstagramSource,
    InvalidInstagramUsername,
)
from core.contracts.types import BrandProfile, InstagramPost, InstagramProfile
from core.costs.models import ApiCost

from apps.leads import instagram
from apps.leads.instagram import ApifyInstagramSource, InstagramNotConfigured
from apps.leads.models import Lead
from apps.leads.repository import DjangoLeadRepository

FIX = Path(__file__).parent / "fixtures"
PROFILE = json.loads((FIX / "apify_instagram_profile.json").read_text("utf-8"))
PRIVATE = json.loads((FIX / "apify_instagram_private.json").read_text("utf-8"))
NOT_FOUND = json.loads((FIX / "apify_instagram_not_found.json").read_text("utf-8"))
TOKEN = "apify_api_SECRETO_ficticio"
URL = instagram.RUN_SYNC_URL
CDN = re.compile(r"https://cdn\.example\.test/.*")

PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
    b"\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x9a\xa0\xa0\x00\x00\x00\x00IEND\xaeB`\x82"
)


def png_response():
    return httpx.Response(200, content=PNG, headers={"content-type": "image/png"})


@pytest.fixture(autouse=True)
def token(settings, db):
    settings.APIFY_TOKEN = TOKEN


@pytest.fixture
def apify():
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as mock:
        mock.run = mock.post(URL).mock(return_value=httpx.Response(200, json=PROFILE))
        yield mock


def test_fetch_ok_mapea_perfil_y_cobra(apify):
    profile = ApifyInstagramSource().fetch("@Ferre.Tornillo")
    assert profile.usuario == "ferre.tornillo"
    assert profile.bio == "Herramientas y más"
    assert profile.seguidores == 1520
    assert len(profile.posts) == 9
    assert profile.posts[0] == InstagramPost("https://cdn.example.test/img1.jpg", "Post 1 ferretería")
    urls = [p.imagen_url for p in profile.posts]
    assert "https://cdn.example.test/vid2.jpg" in urls  # video: imagen de portada
    assert "https://cdn.example.test/child3.jpg" in urls  # carrusel: primera imagen hija
    assert "https://cdn.example.test/img4.jpg" not in urls and len(set(urls)) == 9  # post sin imagen: se saltea
    req = apify.run.calls.last.request
    assert req.headers["Authorization"] == f"Bearer {TOKEN}"
    assert json.loads(req.content) == {"usernames": ["ferre.tornillo"]}
    row = ApiCost.objects.get(proveedor="apify")
    assert row.concepto == "instagram_profile"
    assert row.metadata["usuario"] == "ferre.tornillo" and row.metadata["posts"] == 9


def test_privada(apify):
    apify.run.mock(return_value=httpx.Response(200, json=PRIVATE))
    with pytest.raises(InstagramPrivate):
        ApifyInstagramSource().fetch("cuenta.privada")
    assert ApiCost.objects.filter(proveedor="apify").count() == 1


@pytest.mark.parametrize("body", [[], NOT_FOUND])
def test_no_encontrada(apify, body):
    apify.run.mock(return_value=httpx.Response(200, json=body))
    with pytest.raises(InstagramNotFound):
        ApifyInstagramSource().fetch("no.existe")


def test_sin_token_no_hace_request(settings, apify):
    settings.APIFY_TOKEN = ""
    with pytest.raises(InstagramNotConfigured) as exc:
        ApifyInstagramSource().fetch("ferre")
    assert isinstance(exc.value, InstagramError)
    assert not apify.run.called


def test_presupuesto_agotado_no_hace_request(apify, monkeypatch):
    seen = {}

    def deny(proveedor, estimado=0):
        seen["args"] = (proveedor, estimado)
        return False

    monkeypatch.setattr(costs, "allow", deny)
    with pytest.raises(BudgetExceeded):
        ApifyInstagramSource().fetch("ferre")
    assert seen["args"] == ("apify", instagram.ESTIMATE_USD)
    assert not apify.run.called


def test_http_500_es_instagram_error_sin_token(apify, caplog):
    apify.run.mock(return_value=httpx.Response(500, text=f"boom {TOKEN}"))
    with caplog.at_level(logging.DEBUG), pytest.raises(InstagramError) as exc:
        ApifyInstagramSource().fetch("ferre")
    assert "500" in str(exc.value)
    assert TOKEN not in str(exc.value)
    assert TOKEN not in caplog.text


def test_error_de_red_no_filtra_token(apify):
    apify.run.mock(side_effect=httpx.ConnectError(f"fallo {TOKEN}"))
    with pytest.raises(InstagramError) as exc:
        ApifyInstagramSource().fetch("ferre")
    assert TOKEN not in str(exc.value) and TOKEN not in repr(exc.value)


def test_json_invalido(apify):
    apify.run.mock(return_value=httpx.Response(200, text="no es json"))
    with pytest.raises(InstagramError):
        ApifyInstagramSource().fetch("ferre")


@pytest.mark.parametrize(
    "respuesta, estado",
    [
        (httpx.Response(500, text="boom"), "http_500"),
        (httpx.Response(408, text="run-sync timeout"), "http_408"),  # el actor corrió (y se cobra)
        (httpx.Response(200, text="no es json"), "json_invalido"),
        (httpx.Response(200, json={"no": "es lista"}), "error"),
    ],
)
def test_si_la_corrida_salio_se_registra_el_costo_aunque_falle_despues(apify, respuesta, estado):
    apify.run.mock(return_value=respuesta)
    with pytest.raises(InstagramError):
        ApifyInstagramSource().fetch("ferre")
    row = ApiCost.objects.get(proveedor="apify")
    assert row.usd > 0 and row.metadata["status"] == estado


def test_timeout_de_lectura_registra_el_costo(apify):
    apify.run.mock(side_effect=httpx.ReadTimeout("lento"))
    with pytest.raises(InstagramError):
        ApifyInstagramSource().fetch("ferre")
    assert ApiCost.objects.get(proveedor="apify").metadata["status"] == "sin_respuesta"


def test_sin_conexion_no_registra_costo(apify):
    # El request no llegó a Apify: no hay corrida que pagar.
    apify.run.mock(side_effect=httpx.ConnectError("sin red"))
    with pytest.raises(InstagramError):
        ApifyInstagramSource().fetch("ferre")
    assert not ApiCost.objects.filter(proveedor="apify").exists()


def test_usuario_invalido_no_hace_request(apify):
    with pytest.raises(InvalidInstagramUsername):
        ApifyInstagramSource().fetch("con espacios")
    assert not apify.run.called


# --- usuario_de_url (leads-ig) ---------------------------------------------------


@pytest.mark.parametrize(
    "url, usuario",
    [
        ("https://www.instagram.com/LaEspiga.MJ/", "laespiga.mj"),
        ("https://instagram.com/laespiga.mj?igsh=MXZ0YW", "laespiga.mj"),
        ("instagram.com/laespiga_mj", "laespiga_mj"),
        ("http://m.instagram.com/laespiga/#top", "laespiga"),
        ("https://instagr.am/laespiga", "laespiga"),
        ("https://www.instagram.com/laespiga.mj/reels/", "laespiga.mj"),  # pestaña del perfil
        ("https://www.instagram.com/p/C1abcDEF/", ""),
        ("https://www.instagram.com/reel/C1abcDEF/", ""),
        ("https://www.instagram.com/explore/tags/pan/", ""),
        ("https://www.instagram.com/explore/", ""),
        ("https://www.instagram.com/stories/laespiga/3141/", ""),
        ("https://www.instagram.com/laespiga/p/C1abcDEF/", ""),  # un post, no el perfil
        ("https://www.instagram.com/accounts/login/", ""),
        ("https://www.instagram.com/", ""),
        ("https://l.instagram.com/?u=https%3A%2F%2Fotro.example", ""),
        ("https://www.instagram.com.evil.example/laespiga", ""),
        ("https://evil.example/instagram.com/laespiga", ""),
        ("https://www.facebook.com/laespiga", ""),
        ("ftp://instagram.com/laespiga", ""),
        ("https://www.instagram.com/con espacio/", ""),
        ("", ""),
        (None, ""),
    ],
)
def test_usuario_de_url(url, usuario):
    assert instagram.usuario_de_url(url) == usuario


# --- download_images ------------------------------------------------------------


def _profile(n=5):
    return InstagramProfile("ferre", posts=[InstagramPost(f"https://cdn.example.test/i{i}.jpg") for i in range(n)])


def test_download_saltea_malos():
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as mock:
        mock.get("https://cdn.example.test/i0.jpg").mock(return_value=png_response())
        mock.get("https://cdn.example.test/i1.jpg").mock(return_value=httpx.Response(404))
        mock.get("https://cdn.example.test/i2.jpg").mock(
            return_value=httpx.Response(200, content=b"<html>", headers={"content-type": "text/html"})
        )
        mock.get("https://cdn.example.test/i3.jpg").mock(side_effect=httpx.ReadTimeout("lento"))
        mock.get("https://cdn.example.test/i4.jpg").mock(
            return_value=httpx.Response(
                200, content=b"x" * (instagram.MAX_DOWNLOAD_BYTES + 1), headers={"content-type": "image/jpeg"}
            )
        )
        out = ApifyInstagramSource().download_images(_profile())
    assert len(out) == 1 and isinstance(out[0], bytes) and out[0]
    assert not ApiCost.objects.filter(proveedor="apify").exists()


def test_download_corta_la_imagen_grande_sin_bajarla_entera():
    leidos = []

    def cuerpo():  # sin Content-Length: se lee de a pedazos y se corta al pasar el tope
        for _ in range(100):
            leidos.append(1)
            yield b"x" * (512 * 1024)

    with respx.mock(assert_all_mocked=True) as mock:
        mock.get("https://cdn.example.test/grande.jpg").mock(
            return_value=httpx.Response(200, content=cuerpo(), headers={"content-type": "image/jpeg"})
        )
        assert ApifyInstagramSource()._download("https://cdn.example.test/grande.jpg") is None
    assert len(leidos) <= instagram.MAX_DOWNLOAD_BYTES // (512 * 1024) + 2


def test_download_con_content_length_grande_no_lee_el_cuerpo():
    with respx.mock(assert_all_mocked=True) as mock:
        mock.get("https://cdn.example.test/g.jpg").mock(
            return_value=httpx.Response(
                200, content=b"x" * 10, headers={"content-type": "image/jpeg", "content-length": str(10**9)}
            )
        )
        assert ApifyInstagramSource()._download("https://cdn.example.test/g.jpg") is None


def test_download_respeta_max_images():
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as mock:
        mock.get(CDN).mock(side_effect=lambda r: png_response())
        out = ApifyInstagramSource().download_images(_profile(), max_images=2)
    assert len(out) == 2


def test_download_sin_pillow_descarta_grandes(monkeypatch):
    monkeypatch.setattr(instagram, "_Image", None)
    big = b"x" * (instagram.MAX_RAW_BYTES + 1)
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as mock:
        mock.get("https://cdn.example.test/i0.jpg").mock(
            return_value=httpx.Response(200, content=big, headers={"content-type": "image/jpeg"})
        )
        mock.get("https://cdn.example.test/i1.jpg").mock(return_value=png_response())
        out = ApifyInstagramSource().download_images(_profile(2))
    assert out == [PNG]


def test_download_con_pillow_reduce_a_1024():
    pil = pytest.importorskip("PIL.Image")
    buf = io.BytesIO()
    pil.new("RGB", (3000, 1500), "red").save(buf, "PNG")
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as mock:
        mock.get("https://cdn.example.test/i0.jpg").mock(
            return_value=httpx.Response(200, content=buf.getvalue(), headers={"content-type": "image/png"})
        )
        out = ApifyInstagramSource().download_images(_profile(1))
    img = pil.open(io.BytesIO(out[0]))
    assert img.format == "JPEG" and max(img.size) == 1024


# --- Conformidad ----------------------------------------------------------------


@pytest.fixture
def source(apify):
    def route(request):
        users = json.loads(request.content)["usernames"]
        if users == ["no.existe.jarvis.zzz"]:
            return httpx.Response(200, json=[])
        return httpx.Response(200, json=PROFILE)

    apify.run.mock(side_effect=route)
    return ApifyInstagramSource()


@pytest.mark.parametrize("check", conformance.INSTAGRAM_SOURCE_CHECKS, ids=lambda f: f.__name__)
def test_conformidad_source(source, check):
    check(source)


def test_conformidad_roundtrip_y_privada(apify):
    apify.get(CDN).mock(side_effect=lambda r: png_response())
    conformance.check_instagram_roundtrip(ApifyInstagramSource(), "ferre.tornillo")
    apify.run.mock(return_value=httpx.Response(200, json=PRIVATE))
    conformance.check_instagram_private(ApifyInstagramSource(), "cuenta.privada")


def test_es_instagram_source():
    assert isinstance(ApifyInstagramSource(), InstagramSource)


# --- Repositorio ----------------------------------------------------------------


@pytest.fixture
def repo(db):
    return DjangoLeadRepository()


def test_set_instagram_no_toca_brand_profile(repo):
    lead = repo.upsert_from_place(conformance.make_place())
    repo.set_instagram(lead.id, "ferre")
    repo.save_brand_profile(lead.id, BrandProfile(["#112233"], "x", "y", [], []))
    repo.set_instagram(lead.id, "@Ferre")  # mismo usuario: se conserva
    assert repo.get(lead.id).brand_profile["paleta"] == ["#112233"]


def test_cambiar_de_usuario_limpia_brand_profile(repo):
    lead = repo.upsert_from_place(conformance.make_place())
    repo.set_instagram(lead.id, "uno")
    repo.save_brand_profile(lead.id, BrandProfile(["#112233"], "x", "y", [], []))
    saved = repo.set_instagram(lead.id, "https://instagram.com/Dos/")
    assert saved.instagram == "dos" and saved.brand_profile == {}


def test_upsert_no_pisa_instagram_ni_brand(repo):
    lead = repo.upsert_from_place(conformance.make_place())
    repo.set_instagram(lead.id, "ferre")
    repo.save_brand_profile(lead.id, BrandProfile(["#000000"], "", "formal", [], []))
    repo.upsert_from_place(conformance.make_place(nombre="Otro", rating=3.0))
    row = Lead.objects.get(pk=lead.id)
    assert row.instagram == "ferre" and row.brand_profile["tono"] == "formal" and row.nombre == "Otro"


def test_admin_muestra_instagram():
    from django.contrib.admin.sites import site

    admin = site._registry[Lead]
    assert "instagram" in admin.list_display and "instagram" in admin.search_fields
    assert "brand_profile" in admin.readonly_fields
