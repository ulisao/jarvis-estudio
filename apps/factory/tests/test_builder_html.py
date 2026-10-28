"""8.F1: `TemplateServiceBuilder` en modo HTML (landing a medida) con respaldo de plantilla."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from apps.factory import landing_html as lh
from apps.factory.builder import TemplateServiceBuilder
from apps.factory.models import Deliverable
from apps.factory.tests.test_builder import cf, example, fake_compile  # noqa: F401
from core.contracts import registry
from core.contracts.fakes import FakeLeadRepository, FakeLLMClient, minimal_landing_html
from core.contracts.ports import BudgetExceeded
from core.contracts.types import BrandProfile, InteractionKind, PlaceData, ServiceKind

pytestmark = pytest.mark.django_db


class DiskPhotoStore:
    def __init__(self, root: Path, names: list[str]):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.names = names
        for n in names:
            (root / n).write_bytes(b"img-" + n.encode())

    def save_instagram_photos(self, lead_id, images):  # pragma: no cover
        raise NotImplementedError

    def instagram_photos(self, lead_id):
        return [str(self.root / n) for n in sorted(self.names)]


@pytest.fixture(autouse=True)
def _settings(settings, tmp_path):
    settings.BUILDS_DIR = tmp_path / "builds"
    settings.CLOUDFLARE_API_TOKEN = "cf-test-token"
    settings.CLOUDFLARE_ACCOUNT_ID = "acc123"
    settings.LANDING_MODO = "html"
    settings.LANDING_USAR_FOTOS_IG = True
    inspo = tmp_path / "inspo"
    (inspo / "gastronomia").mkdir(parents=True)
    for i in (1, 2, 3, 4):
        (inspo / "gastronomia" / f"0{i}-x.webp").write_bytes(b"ref%d" % i)
    (inspo / "ESTILOS.md").write_text(
        "## 3. Cálido (`calido`)\n- Referencias:\n"
        + "".join(f"  - `gastronomia/0{i}-x.webp`\n" for i in (1, 2, 3, 4)),
        encoding="utf-8",
    )
    settings.INSPO_DIR = inspo
    registry.reset()
    yield settings
    registry.reset()


def make_lead(repo, *, telefono="03472 42-1234", direccion="San Martín 123", rubro="Panadería", brand=None):
    lead = repo.upsert_from_place(
        PlaceData(
            place_id="p-1", nombre="Panadería La Espiga", direccion=direccion, telefono=telefono,
            rubro=rubro, localidad="Marcos Juárez",
        )
    )
    if brand is not None:
        repo.save_brand_profile(lead.id, brand)
    return lead


def builder_for(repo, llm, calls=None):
    return TemplateServiceBuilder(repo=repo, llm=llm, compile_fn=fake_compile(calls), pages_factory=None)


def llm_with(*htmls, **kw):
    return FakeLLMClient(
        landing_htmls=list(htmls), contents={ServiceKind.LANDING: example("landing")}, **kw
    )


def html_calls(llm):
    return [c[1] for c in llm.calls if c[0] == "generate_landing_html"]


@pytest.fixture
def repo():
    return FakeLeadRepository()


# --- camino feliz --------------------------------------------------------------------


def test_build_html_con_fotos_de_stock(repo, cf, tmp_path):
    lead = make_lead(repo)
    repo.add_interaction(lead.id, InteractionKind.NOTA, "Abren de 7 a 13")
    llm = llm_with()
    compiled = []
    d = builder_for(repo, llm, compiled).build(ServiceKind.LANDING, lead.id)

    assert compiled == []  # sin compilar
    row = Deliverable.objects.get(pk=d.id)
    site = Path(row.build_path)
    assert site.name == "out" and site.parent.parent == tmp_path / "builds"
    juego = "panaderia"
    esperadas = [f"fotos/{juego}/{n}" for n in ["hero.webp", *(f"{i}.webp" for i in range(1, 7))]]
    assert d.content == {"modo": "html", "bytes": len((site / "index.html").read_bytes()), "fotos": esperadas}
    assert row.content["modo"] == "html" and row.error == "" and row.nota == ""
    for src in esperadas:
        assert (site / src).is_file()
    html = (site / "index.html").read_text(encoding="utf-8")
    assert all(src in html for src in esperadas)
    assert "noindex" in html and (site / "_headers").exists() and (site / "robots.txt").exists()
    headers = (site / "_headers").read_text(encoding="utf-8")
    assert "script-src 'none'" in headers and "base-uri 'none'" in headers  # la landing a medida va sin JS
    assert d.preview_url.startswith("https://jv-") and d.preview_url.endswith(".pages.dev")
    assert row.modelo == "sonnet" and not row.modelo_economico
    # no se pidió contenido JSON a la plantilla
    assert not [c for c in llm.calls if c[0] == "generate_content"]
    # campos que faltan del lead: tiene teléfono, dirección y horario en notas
    assert d.campos_completar == []

    call, = html_calls(llm)
    assert call["srcs"] == esperadas and call["n_referencias"] == 3 and call["previous_error"] is None
    assert call["lead_context"]["nombre"] == "Panadería La Espiga"

    # publicado con el index.html y las fotos
    deploy = next(c for c in cf.calls if c.request.url.path.endswith("/deployments"))
    body = deploy.request.content.decode()
    assert '"/index.html"' in body and f'"/fotos/{juego}/hero.webp"' in body


def test_build_html_con_fotos_de_ig_y_campos_faltantes(repo, cf, tmp_path):
    lead = make_lead(repo, telefono="", direccion="", brand=BrandProfile(paleta=["#112233"], fotos_utiles=[3, 0]))
    store = DiskPhotoStore(tmp_path / "media", ["00.jpg", "01.jpg", "03.webp"])
    llm = llm_with()
    with registry.override("instagram_photo_store", store):
        d = builder_for(repo, llm).build(ServiceKind.LANDING, lead.id)

    assert d.content["fotos"] == ["fotos/ig/03.webp", "fotos/ig/00.jpg"]
    site = Path(d.build_path)
    assert (site / "fotos/ig/03.webp").read_bytes() == b"img-03.webp"
    assert (site / "fotos/ig/00.jpg").read_bytes() == b"img-00.jpg"
    assert not (site / "fotos/ig/01.jpg").exists()
    assert d.campos_completar == ["whatsapp", "direccion", "horarios"]
    assert html_calls(llm)[0]["srcs"] == ["fotos/ig/03.webp", "fotos/ig/00.jpg"]


def test_solo_copia_las_fotos_que_el_html_usa(repo, cf):
    lead = make_lead(repo)
    html = minimal_landing_html(["fotos/panaderia/hero.webp", "fotos/panaderia/2.webp"], "La Espiga")
    d = builder_for(repo, llm_with(html)).build(ServiceKind.LANDING, lead.id)
    assert d.content["fotos"] == ["fotos/panaderia/hero.webp", "fotos/panaderia/2.webp"]
    site = Path(d.build_path)
    assert not (site / "fotos/panaderia/1.webp").exists()


def test_referencias_segun_tema_del_perfil(repo, cf, settings, tmp_path):
    inspo = tmp_path / "inspo"
    (inspo / "gastronomia").mkdir(exist_ok=True)
    (inspo / "ESTILOS.md").write_text(
        "## 1. Oscuro (`oscuro`)\n  - `gastronomia/01-x.webp`\n\n## 3. Cálido (`calido`)\n  - `gastronomia/02-x.webp`\n"
        "  - `gastronomia/03-x.webp`\n",
        encoding="utf-8",
    )
    lead = make_lead(repo)
    llm = llm_with()
    builder_for(repo, llm).build(ServiceKind.LANDING, lead.id)
    assert html_calls(llm)[0]["n_referencias"] == 2  # gastronomía -> tema cálido
    lead2 = make_lead(repo, brand=None)
    repo.leads[lead2.id].brand_profile = {"tema": "oscuro", "fotos_utiles": []}
    llm2 = llm_with()
    builder_for(repo, llm2).build(ServiceKind.LANDING, lead2.id)
    assert html_calls(llm2)[0]["n_referencias"] == 1


def test_sin_inspo_manda_referencias_vacias(repo, cf, settings, tmp_path):
    settings.INSPO_DIR = tmp_path / "no-hay"
    lead = make_lead(repo)
    llm = llm_with()
    d = builder_for(repo, llm).build(ServiceKind.LANDING, lead.id)
    assert html_calls(llm)[0]["n_referencias"] == 0 and d.content["modo"] == "html"


def test_sin_credenciales_deja_el_build_local_con_error(repo, settings):
    settings.CLOUDFLARE_API_TOKEN = ""
    lead = make_lead(repo)
    d = builder_for(repo, llm_with()).build(ServiceKind.LANDING, lead.id)
    assert d.content["modo"] == "html" and d.preview_url == "" and "CLOUDFLARE" in d.error
    assert (Path(d.build_path) / "index.html").is_file()


def test_noindex_se_inyecta_en_el_index(repo, cf):
    lead = make_lead(repo)
    html = minimal_landing_html(["fotos/panaderia/hero.webp"]).replace('<meta name="robots" content="noindex">', "")
    d = builder_for(repo, llm_with(html)).build(ServiceKind.LANDING, lead.id)
    assert 'content="noindex"' in (Path(d.build_path) / "index.html").read_text(encoding="utf-8")
    assert d.content["modo"] == "html"


# --- reintento ------------------------------------------------------------------------


def test_html_invalido_reintenta_con_previous_error_y_usa_el_segundo(repo, cf):
    lead = make_lead(repo)
    malo = minimal_landing_html(["fotos/panaderia/hero.webp"]).replace("<h1>", "<h1>[COMPLETAR] ")
    bueno = minimal_landing_html(["fotos/panaderia/hero.webp"], "Buena")
    llm = llm_with(malo, bueno)
    d = builder_for(repo, llm).build(ServiceKind.LANDING, lead.id)

    primero, segundo = html_calls(llm)
    assert primero["previous_error"] is None
    assert "[COMPLETAR]" in segundo["previous_error"]
    assert d.content["modo"] == "html" and "Buena" in (Path(d.build_path) / "index.html").read_text(encoding="utf-8")
    assert Deliverable.objects.get(pk=d.id).nota == ""


# --- respaldo -------------------------------------------------------------------------


def assert_respaldo(repo, lead, llm, *, fragmento_nota, compiled):
    row = Deliverable.objects.get(lead_id=lead.id)
    d = row.to_contract()
    assert len(compiled) == 1  # se compiló la plantilla
    assert d.content != {} and d.content.get("modo") != "html"
    assert fragmento_nota in row.nota
    assert row.error == "" and row.preview_url.startswith("https://jv-")  # el preview de plantilla se conserva
    assert [c for c in llm.calls if c[0] == "generate_content"]
    return row


def test_respaldo_html_invalido_dos_veces(repo, cf):
    lead = make_lead(repo)
    malo = minimal_landing_html(["fotos/panaderia/hero.webp"]).replace("<h1>", "<h1>[COMPLETAR] ")
    llm = llm_with(malo, malo, malo)
    compiled = []
    builder_for(repo, llm, compiled).build(ServiceKind.LANDING, lead.id)
    assert len(html_calls(llm)) == 2  # un reintento, no más
    row = assert_respaldo(repo, lead, llm, fragmento_nota="no validó después de un reintento", compiled=compiled)
    assert "[COMPLETAR]" in row.nota
    assert (Path(row.build_path) / "index.html").exists()
    assert not (Path(row.build_path) / "fotos" / "panaderia").exists()


def test_respaldo_budget_exceeded(repo, cf):
    lead = make_lead(repo)
    llm = llm_with(landing_budget_exceeded=True)
    compiled = []
    builder_for(repo, llm, compiled).build(ServiceKind.LANDING, lead.id)
    assert_respaldo(repo, lead, llm, fragmento_nota="sin presupuesto de Sonnet", compiled=compiled)


def test_respaldo_budget_exceeded_en_el_reintento(repo, cf):
    lead = make_lead(repo)

    class Agota(FakeLLMClient):
        def generate_landing_html(self, *a, **kw):
            if html_calls(self):
                raise BudgetExceeded("se acabó")
            return super().generate_landing_html(*a, **kw)

    malo = minimal_landing_html(["fotos/panaderia/hero.webp"]).replace("<h1>", "<h1>[COMPLETAR] ")
    llm = Agota(landing_htmls=[malo], contents={ServiceKind.LANDING: example("landing")})
    compiled = []
    builder_for(repo, llm, compiled).build(ServiceKind.LANDING, lead.id)
    assert_respaldo(repo, lead, llm, fragmento_nota="sin presupuesto de Sonnet", compiled=compiled)


def test_respaldo_excepcion_del_sdk(repo, cf):
    lead = make_lead(repo)

    class Roto(FakeLLMClient):
        def generate_landing_html(self, *a, **kw):
            raise RuntimeError("anthropic 529 overloaded")

    llm = Roto(contents={ServiceKind.LANDING: example("landing")})
    compiled = []
    builder_for(repo, llm, compiled).build(ServiceKind.LANDING, lead.id)
    assert_respaldo(repo, lead, llm, fragmento_nota="RuntimeError: anthropic 529 overloaded", compiled=compiled)


def test_respaldo_si_no_se_pueden_leer_las_fotos(repo, cf, settings, tmp_path):
    lead = make_lead(repo)
    settings.FACTORY_TEMPLATES_DIR = tmp_path / "sin-plantillas"  # sin fotos.json
    llm = llm_with()
    with pytest.raises(Exception):  # sin plantilla tampoco hay respaldo: el error sube como siempre
        builder_for(repo, llm).build(ServiceKind.LANDING, lead.id)
    assert not html_calls(llm)


def test_respaldo_conserva_el_diseno_del_flujo_de_plantilla_con_ig(repo, cf, tmp_path):
    lead = make_lead(repo, brand=BrandProfile(paleta=["#112233", "#445566"], fotos_utiles=[0]))
    store = DiskPhotoStore(tmp_path / "media", ["00.jpg"])
    llm = llm_with(landing_budget_exceeded=True)
    compiled = []
    with registry.override("instagram_photo_store", store):
        builder_for(repo, llm, compiled).build(ServiceKind.LANDING, lead.id)
    _, build_dir = compiled[0]
    content = json.loads((build_dir / "content.json").read_text())
    assert content["galeria"][0]["src"] == "/fotos/ig/00.jpg"
    assert (build_dir / "public" / "fotos" / "ig" / "00.jpg").exists()


# --- modo plantilla intacto ------------------------------------------------------------


def test_modo_plantilla_no_llama_al_modelo_html(repo, cf, settings):
    settings.LANDING_MODO = "plantilla"
    lead = make_lead(repo)
    llm = llm_with()
    compiled = []
    d = builder_for(repo, llm, compiled).build(ServiceKind.LANDING, lead.id)
    assert not html_calls(llm) and len(compiled) == 1
    assert d.content.get("modo") != "html" and Deliverable.objects.get(pk=d.id).nota == ""


def test_otros_servicios_ignoran_el_modo_html(repo, cf):
    lead = make_lead(repo)
    llm = FakeLLMClient(contents={ServiceKind.BOT_WHATSAPP: example("bot_whatsapp")})
    compiled = []
    builder_for(repo, llm, compiled).build(ServiceKind.BOT_WHATSAPP, lead.id)
    assert not html_calls(llm) and len(compiled) == 1
