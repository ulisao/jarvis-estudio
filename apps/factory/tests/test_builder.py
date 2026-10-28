"""3.F4: TemplateServiceBuilder con LLM fake, compilación mockeada y Cloudflare mockeado (respx)."""

from __future__ import annotations

import copy
import json
import re
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
import respx
from django.utils import timezone
from freezegun import freeze_time

from core.contracts import registry
from core.contracts.conformance import check_service_builder_roundtrip
from core.contracts.fakes import FakeLeadRepository, FakeLLMClient
from core.contracts.ports import BudgetExceeded, LeadNotFound, ServiceBuilder
from core.contracts.types import DeliverableStatus, InteractionKind, Lead, PlaceData, ServiceKind
from apps.factory import builder as builder_mod
from apps.factory.builder import (
    TemplateServiceBuilder,
    find_completar,
    json_path,
    lead_context,
    project_name,
    purge_old_previews,
)
from apps.factory.compile import BuildError, compile_remote, default_compile
from apps.factory.models import Deliverable
from apps.factory.pages import PagesClient, asset_hash
from apps.factory.tasks import build_deliverable
from apps.factory.tasks import purge_old_previews as purge_task

pytestmark = pytest.mark.django_db

TEMPLATES = Path(__file__).resolve().parents[3] / "templates_repo"
CF = "https://api.cloudflare.com/client/v4"
ACCOUNT = "acc123"
PROJECT_RE = rf"{re.escape(CF)}/accounts/{ACCOUNT}/pages/projects"


def example(kind: str) -> dict:
    return json.loads((TEMPLATES / kind / "content.example.json").read_text(encoding="utf-8"))


# --- fixtures ----------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _settings(settings, tmp_path):
    settings.BUILDS_DIR = tmp_path / "builds"
    settings.LANDING_MODO = "plantilla"  # estos tests cubren el flujo de plantilla (8.F1: el default es html)
    settings.CLOUDFLARE_API_TOKEN = "cf-test-token"
    settings.CLOUDFLARE_ACCOUNT_ID = ACCOUNT
    registry.reset()
    yield settings
    registry.reset()


@pytest.fixture
def repo():
    r = FakeLeadRepository()
    lead = r.upsert_from_place(
        PlaceData(
            place_id="p-1",
            nombre="Panadería La Espiga",
            direccion="San Martín 123",
            telefono="03472 42-1234",
            rating=4.6,
            user_rating_count=87,
            rubro="Panadería",
            localidad="Marcos Juárez",
        )
    )
    r.add_interaction(lead.id, InteractionKind.NOTA, "Abren de 7 a 13, quieren vender tortas por encargo")
    r.add_interaction(lead.id, InteractionKind.ESTADO, "sugerido -> contactar")
    return r


@pytest.fixture
def lead_id(repo):
    return next(iter(repo.leads))


def fake_compile(calls: list | None = None):
    """Simula `npm run build|render`: deja la salida donde la dejaría la plantilla."""

    def compile_fn(kind, build_dir):
        if calls is not None:
            calls.append((kind, build_dir))
        assert (build_dir / "content.json").exists()
        assert (build_dir / "package.json").exists()
        assert not (build_dir / "node_modules").exists()
        if kind == ServiceKind.LANDING:
            out = build_dir / "out"
            out.mkdir()
            (out / "index.html").write_text('<!DOCTYPE html><html lang="es-AR"><head><meta charSet="utf-8"/></head><body>hola</body></html>')
            (out / "_next").mkdir()
            (out / "_next" / "app.js").write_text("console.log(1)")
            return out
        name = "flow.json" if kind == ServiceKind.BOT_WHATSAPP else "assistant.json"
        out = build_dir / "dist" / name
        out.parent.mkdir()
        out.write_text(json.dumps({"rendered": True}))
        return out

    return compile_fn


@pytest.fixture
def cf():
    """Cloudflare Pages mockeado entero."""
    with respx.mock(assert_all_called=False) as mock:
        mock.get(url__regex=rf"{PROJECT_RE}/[^/]+$").respond(404, json={"success": False, "errors": [{"code": 8000007, "message": "not found"}]})

        def create(request):
            name = json.loads(request.content)["name"]
            return httpx.Response(200, json={"success": True, "result": {"name": name, "subdomain": f"{name}.pages.dev"}})

        mock.post(url__regex=rf"{PROJECT_RE}$").mock(side_effect=create)
        mock.get(url__regex=rf"{PROJECT_RE}/[^/]+/upload-token$").respond(200, json={"success": True, "result": {"jwt": "jwt-123"}})

        def missing(request):
            return httpx.Response(200, json={"success": True, "result": json.loads(request.content)["hashes"]})

        mock.post(f"{CF}/pages/assets/check-missing").mock(side_effect=missing)
        mock.post(f"{CF}/pages/assets/upload").respond(200, json={"success": True, "result": None})
        mock.post(f"{CF}/pages/assets/upsert-hashes").respond(200, json={"success": True, "result": None})

        def deploy(request):
            name = request.url.path.split("/")[-2]
            return httpx.Response(200, json={"success": True, "result": {"id": "dep1", "url": f"https://a1b2c3d4.{name}.pages.dev"}})

        mock.post(url__regex=rf"{PROJECT_RE}/[^/]+/deployments$").mock(side_effect=deploy)
        mock.delete(url__regex=rf"{PROJECT_RE}/[^/]+$").respond(200, json={"success": True, "result": None})
        yield mock


def make_builder(repo, llm=None, calls=None):
    llm = llm or FakeLLMClient(contents={
        ServiceKind.LANDING: example("landing"),
        ServiceKind.BOT_WHATSAPP: example("bot_whatsapp"),
        ServiceKind.RECEPCIONISTA: example("recepcionista"),
    })
    return TemplateServiceBuilder(repo=repo, llm=llm, compile_fn=fake_compile(calls)), llm


# --- criterio de aceptación ---------------------------------------------------------


def test_lead_de_fixture_termina_en_url_de_preview(repo, lead_id, cf, tmp_path):
    calls = []
    builder, llm = make_builder(repo, calls=calls)
    d = builder.build(ServiceKind.LANDING, lead_id)

    assert d.estado == DeliverableStatus.BORRADOR
    # URL del proyecto, no la del deploy (`<hash>.<proyecto>`): esa da error SSL los primeros minutos.
    assert re.fullmatch(r"https://jv-[a-z0-9-]+\.pages\.dev", d.preview_url), d.preview_url
    assert d.kind == ServiceKind.LANDING and d.lead_id == lead_id
    row = Deliverable.objects.get(pk=d.id)
    assert row.pages_project in d.preview_url and row.error == ""
    assert row.modelo == "sonnet" and not row.modelo_economico

    # build en builds/<lead>-<fecha>/ con el content.json generado
    (kind, build_dir), = calls
    assert build_dir.parent == tmp_path / "builds"
    assert re.fullmatch(rf"{lead_id}-\d{{8}}-\d{{6}}", build_dir.name)
    # `instagram` lo pone el builder desde el lead (7.F1); el lead de este fixture no tiene, así que no queda
    esperado = {k: v for k, v in example("landing").items() if k != "instagram"}
    assert json.loads((build_dir / "content.json").read_text()) == esperado
    assert row.build_path == str(build_dir / "out")

    # contexto del lead: ficha + web_check + notas (sin cambios de estado)
    ctx = llm.calls[0][1]["lead_context"]
    assert ctx["nombre"] == "Panadería La Espiga" and ctx["cantidad_resenas"] == 87
    assert ctx["notas"] == ["Abren de 7 a 13, quieren vender tortas por encargo"]
    assert "web_check" in ctx

    # noindex en el preview
    out = build_dir / "out"
    headers = (out / "_headers").read_text()
    assert "X-Robots-Tag: noindex" in headers
    # CSP del preview: el export de Next necesita sus scripts; nada de <base> ni formularios
    assert "Content-Security-Policy: default-src 'none';" in headers
    assert "script-src 'self' 'unsafe-inline'" in headers
    assert "base-uri 'none'" in headers and "form-action 'none'" in headers
    assert "font-src 'self' https://fonts.gstatic.com" in headers
    assert "Disallow: /" in (out / "robots.txt").read_text()
    assert '<meta name="robots" content="noindex, nofollow">' in (out / "index.html").read_text()

    # Direct Upload: manifest con los assets y _headers aparte
    deploy_call = next(c for c in cf.calls if c.request.url.path.endswith("/deployments"))
    body = deploy_call.request.content.decode()
    assert 'name="manifest"' in body and 'name="_headers"' in body
    manifest = json.loads(re.search(r'name="manifest"\r\n\r\n(.*?)\r\n--', body, re.S).group(1))
    assert set(manifest) == {"/index.html", "/_next/app.js", "/robots.txt"}
    upload = next(c for c in cf.calls if c.request.url.path.endswith("/assets/upload"))
    assert upload.request.headers["authorization"] == "Bearer jwt-123"
    create = next(c for c in cf.calls if c.request.method == "POST" and c.request.url.path.endswith("/projects"))
    assert create.request.headers["authorization"] == "Bearer cf-test-token"


def test_conformidad_service_builder(repo, lead_id, cf):
    builder, _ = make_builder(repo)
    assert isinstance(builder, ServiceBuilder)
    check_service_builder_roundtrip(builder, lead_id)


def test_estimate_usd():
    b = TemplateServiceBuilder(repo=FakeLeadRepository(), llm=FakeLLMClient())
    assert b.estimate_usd(ServiceKind.LANDING) == Decimal("0.50")
    assert isinstance(b.estimate_usd(ServiceKind.BOT_WHATSAPP), Decimal)
    with pytest.raises(ValueError):
        b.estimate_usd(ServiceKind.NINGUNO)


def test_get_devuelve_el_deliverable(repo, lead_id, cf):
    builder, _ = make_builder(repo)
    d = builder.build(ServiceKind.LANDING, lead_id)
    again = builder.get(d.id)
    assert again.preview_url == d.preview_url and again.campos_completar == d.campos_completar
    assert builder.get(9999) is None


# --- validación y reintento ---------------------------------------------------------


def test_reintento_con_previous_error(repo, lead_id, cf):
    invalido = copy.deepcopy(example("landing"))
    del invalido["nombre"]
    invalido["campo_raro"] = 1
    llm = FakeLLMClient(contents={ServiceKind.LANDING: [invalido, example("landing")]})
    builder, _ = make_builder(repo, llm=llm)
    d = builder.build(ServiceKind.LANDING, lead_id)

    assert d.preview_url.startswith("https://")
    gen = [c for c in llm.calls if c[0] == "generate_content"]
    assert len(gen) == 2
    assert gen[0][1]["previous_error"] is None
    err = gen[1][1]["previous_error"]
    assert "nombre" in err and "campo_raro" in err


def test_doble_falla_queda_borrador_con_error_sin_preview(repo, lead_id, cf):
    invalido = {"version": 1, "nombre": "x"}
    llm = FakeLLMClient(contents={ServiceKind.LANDING: [invalido, invalido]})
    calls = []
    builder, _ = make_builder(repo, llm=llm, calls=calls)
    d = builder.build(ServiceKind.LANDING, lead_id)

    assert d.estado == DeliverableStatus.BORRADOR and d.preview_url == ""
    row = Deliverable.objects.get(pk=d.id)
    assert "no validó" in row.error and "rubro" in row.error
    assert calls == [] and cf.calls.call_count == 0
    assert len([c for c in llm.calls if c[0] == "generate_content"]) == 2


def test_completar_listados(repo, lead_id, cf):
    content = example("landing")
    content["eslogan"] = "[COMPLETAR]"
    content["servicios"][1]["descripcion"] = "[COMPLETAR]"
    content["colores"]["primario"] = "[COMPLETAR]"
    builder, _ = make_builder(repo, llm=FakeLLMClient(contents={ServiceKind.LANDING: content}))
    d = builder.build(ServiceKind.LANDING, lead_id)
    assert d.campos_completar == ["eslogan", "servicios[1].descripcion", "colores.primario"]
    assert Deliverable.objects.get(pk=d.id).pendientes == d.campos_completar


def test_modelo_economico(repo, lead_id, cf):
    llm = FakeLLMClient(contents={ServiceKind.LANDING: example("landing")}, sonnet_blocked=True)
    builder, _ = make_builder(repo, llm=llm)
    d = builder.build(ServiceKind.LANDING, lead_id)
    assert d.modelo_economico
    assert Deliverable.objects.get(pk=d.id).modelo == "haiku"


# --- errores de contrato ------------------------------------------------------------


def test_lead_inexistente(repo):
    builder, _ = make_builder(repo)
    with pytest.raises(LeadNotFound):
        builder.build(ServiceKind.LANDING, 999)


def test_ninguno_es_value_error(repo, lead_id):
    builder, _ = make_builder(repo)
    with pytest.raises(ValueError):
        builder.build(ServiceKind.NINGUNO, lead_id)


def test_sin_presupuesto_propaga(repo, lead_id):
    builder, _ = make_builder(repo, llm=FakeLLMClient(budget_exceeded=True))
    with pytest.raises(BudgetExceeded):
        builder.build(ServiceKind.LANDING, lead_id)
    assert not Deliverable.objects.exists()


# --- sin credenciales / fallas externas -------------------------------------------------


def test_sin_credenciales_de_cloudflare(repo, lead_id, settings):
    settings.CLOUDFLARE_API_TOKEN = ""
    with respx.mock(assert_all_called=False) as mock:
        builder, _ = make_builder(repo)
        d = builder.build(ServiceKind.LANDING, lead_id)
        assert mock.calls.call_count == 0
    row = Deliverable.objects.get(pk=d.id)
    assert d.preview_url == "" and d.estado == DeliverableStatus.BORRADOR
    assert "CLOUDFLARE_API_TOKEN" in row.error
    assert Path(row.build_path, "index.html").exists()


def test_cloudflare_falla_no_revienta(repo, lead_id):
    with respx.mock() as mock:
        mock.get(url__regex=rf"{PROJECT_RE}/[^/]+$").respond(403, json={"success": False, "errors": [{"code": 10000, "message": "Authentication error"}]})
        builder, _ = make_builder(repo)
        d = builder.build(ServiceKind.LANDING, lead_id)
    row = Deliverable.objects.get(pk=d.id)
    assert d.preview_url == "" and "Authentication error" in row.error


def test_compilacion_falla_no_revienta(repo, lead_id, cf):
    def broken(kind, build_dir):
        raise BuildError("next build salió con 1")

    builder = TemplateServiceBuilder(repo=repo, llm=FakeLLMClient(contents={ServiceKind.LANDING: example("landing")}), compile_fn=broken)
    d = builder.build(ServiceKind.LANDING, lead_id)
    row = Deliverable.objects.get(pk=d.id)
    assert d.preview_url == "" and "next build" in row.error and row.build_path
    assert cf.calls.call_count == 0


# --- bot y recepcionista -------------------------------------------------------------


@pytest.mark.parametrize("kind,archivo", [(ServiceKind.BOT_WHATSAPP, "flow.json"), (ServiceKind.RECEPCIONISTA, "assistant.json")])
def test_bot_y_recepcionista_sin_pages(repo, lead_id, kind, archivo):
    with respx.mock(assert_all_called=False) as mock:
        builder, _ = make_builder(repo)
        d = builder.build(kind, lead_id)
        assert mock.calls.call_count == 0
    row = Deliverable.objects.get(pk=d.id)
    assert d.preview_url == "" and row.error == "" and row.pages_project == ""
    assert row.build_path.endswith(f"dist/{archivo}") and Path(row.build_path).exists()
    assert d.content == example(kind.value)


# --- nombre de proyecto ---------------------------------------------------------------


@pytest.mark.parametrize("nombre", [
    "Panadería La Espiga",
    "ÑANDÚ & Cía. — Café/Bar!!!",
    "x" * 200,
    "   ",
    "---",
    "Almacén 24 hs",
])
def test_nombre_de_proyecto_valido(nombre):
    name = project_name(Lead(id=123456, nombre=nombre), 987654)
    assert len(name) <= 58
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name), name
    assert name.startswith("jv") and name.endswith("-123456-987654")


def test_nombre_de_proyecto_legible():
    assert project_name(Lead(id=7, nombre="Panadería La Espiga"), 3) == "jv-panaderia-la-espiga-7-3"


# --- purge ------------------------------------------------------------------------------


def test_purge_a_los_60_dias(repo, lead_id, cf):
    builder, _ = make_builder(repo)
    with freeze_time("2026-01-01 12:00:00+00:00"):
        viejo = builder.build(ServiceKind.LANDING, lead_id)
    with freeze_time("2026-02-20 12:00:00+00:00"):
        nuevo = builder.build(ServiceKind.LANDING, lead_id)
    with freeze_time("2026-02-25 12:00:00+00:00"):  # 55 días: nada
        assert purge_task.delay().get() == 0
    with freeze_time("2026-03-03 12:00:00+00:00"):  # 61 días
        assert purge_task.delay().get() == 1
        assert purge_old_previews() == 0  # idempotente

    v, n = Deliverable.objects.get(pk=viejo.id), Deliverable.objects.get(pk=nuevo.id)
    assert v.preview_url == "" and v.preview_borrado_at is not None
    assert n.preview_url.startswith("https://") and n.preview_borrado_at is None
    deletes = [c for c in cf.calls if c.request.method == "DELETE"]
    assert len(deletes) == 1 and deletes[0].request.url.path.endswith(f"/projects/{v.pages_project}")


def test_purge_sin_credenciales_no_borra(repo, lead_id, cf, settings):
    builder, _ = make_builder(repo)
    d = builder.build(ServiceKind.LANDING, lead_id)
    Deliverable.objects.filter(pk=d.id).update(created_at=timezone.now() - timedelta(days=90))
    settings.CLOUDFLARE_ACCOUNT_ID = ""
    assert purge_old_previews() == 0
    assert Deliverable.objects.get(pk=d.id).preview_url.startswith("https://")


def test_purge_proyecto_ya_borrado_cuenta(repo, lead_id, cf):
    builder, _ = make_builder(repo)
    d = builder.build(ServiceKind.LANDING, lead_id)
    Deliverable.objects.filter(pk=d.id).update(created_at=timezone.now() - timedelta(days=61))
    cf.delete(url__regex=rf"{PROJECT_RE}/[^/]+$").respond(404, json={"success": False, "errors": []})
    assert purge_old_previews() == 1


# --- tarea de Celery -----------------------------------------------------------------


def test_tarea_build_deliverable(repo, lead_id, cf, settings):
    settings.FABRICA_ACTIVA = True
    builder, _ = make_builder(repo)
    with registry.override("service_builder", builder):
        deliverable_id = build_deliverable.delay("landing", lead_id).get()
    row = Deliverable.objects.get(pk=deliverable_id)
    assert row.preview_url.startswith("https://") and row.estado == "borrador"


def test_tarea_build_deliverable_con_la_fabrica_apagada_no_arma(repo, lead_id, settings):
    settings.FABRICA_ACTIVA = False
    builder, llm = make_builder(repo)
    with registry.override("service_builder", builder):
        assert build_deliverable("landing", lead_id) is None
    assert llm.calls == [] and not Deliverable.objects.exists()


# --- helpers --------------------------------------------------------------------------


def test_json_path_y_find_completar():
    assert json_path(["servicios", 1, "descripcion"]) == "servicios[1].descripcion"
    assert json_path([]) == "(raíz)"
    assert find_completar({"a": [{"b": "[COMPLETAR]"}, "ok"], "c": {"d": "[COMPLETAR]"}}) == ["a[0].b", "c.d"]


def test_lead_context_sin_notas():
    ctx = lead_context(Lead(id=1, nombre="X", web_check={"exists": False}), [])
    assert ctx["notas"] == [] and ctx["web_check"] == {"exists": False}


def test_copia_ignora_node_modules(repo, lead_id, cf, settings, tmp_path):
    tpl = tmp_path / "tpl"
    import shutil

    shutil.copytree(TEMPLATES / "landing", tpl / "landing", ignore=shutil.ignore_patterns("node_modules"))
    (tpl / "landing" / "node_modules").mkdir()
    (tpl / "landing" / "content.json").write_text("{}")
    settings.FACTORY_TEMPLATES_DIR = tpl
    builder, _ = make_builder(repo)
    d = builder.build(ServiceKind.LANDING, lead_id)  # fake_compile chequea que no haya node_modules
    assert d.preview_url.startswith("https://")


def test_asset_hash_estable():
    assert asset_hash(b"hola", "html") == asset_hash(b"hola", "html")
    assert asset_hash(b"hola", "html") != asset_hash(b"hola", "js")
    assert len(asset_hash(b"x", "css")) == 32


def test_content_type_de_fotos_y_fuentes_de_la_landing():
    from apps.factory.pages import content_type

    assert content_type("hero.webp") == "image/webp"
    assert content_type("outfit.woff2") == "font/woff2"
    assert content_type("icon.svg") == "image/svg+xml"
    assert content_type("index.html") == "text/html"
    assert content_type("x.desconocido") == "application/octet-stream"


def test_deploy_sube_binarios_anidados_con_su_content_type(cf, tmp_path):
    site = tmp_path / "out"
    (site / "fotos" / "gastronomia").mkdir(parents=True)
    (site / "fonts").mkdir()
    (site / "index.html").write_text("<html></html>")
    (site / "fotos" / "gastronomia" / "hero.webp").write_bytes(b"RIFF\x00\x01\x02WEBP")
    (site / "fonts" / "inter.woff2").write_bytes(b"wOF2\x00\x01")
    PagesClient("cf-test-token", ACCOUNT).deploy("jv-x", site)

    upload = next(c for c in cf.calls if c.request.url.path.endswith("/assets/upload"))
    batch = json.loads(upload.request.content)
    ctypes = sorted(item["metadata"]["contentType"] for item in batch)
    assert ctypes == ["font/woff2", "image/webp", "text/html"]
    assert all(item["base64"] for item in batch)
    deploy_call = next(c for c in cf.calls if c.request.url.path.endswith("/deployments"))
    body = deploy_call.request.content.decode()
    manifest = json.loads(re.search(r'name="manifest"\r\n\r\n(.*?)\r\n--', body, re.S).group(1))
    assert set(manifest) == {"/index.html", "/fotos/gastronomia/hero.webp", "/fonts/inter.woff2"}


def test_landing_copia_public_con_fotos_y_fuentes(tmp_path):
    """`COPY_IGNORE` no debe filtrar `public/` (fotos, fuentes): salen en `out/` al compilar."""
    from apps.factory.builder import COPY_IGNORE

    src = TEMPLATES / "landing"
    ignorados = COPY_IGNORE(str(src / "public"), ["fotos", "fonts", "CREDITOS.md"])
    assert not ignorados
    assert (src / "public" / "fotos" / "panaderia" / "hero.webp").is_file()
    assert (src / "public" / "fonts" / "inter.woff2").is_file()


def test_pages_client_sin_credenciales():
    from apps.factory.pages import PagesError

    with pytest.raises(PagesError):
        PagesClient("", ACCOUNT)


@pytest.mark.parametrize("name", ["ulisao-estudio", "friese", "jv", "xjv-a-1-2"])
def test_delete_project_solo_borra_previews_jv(name):
    from apps.factory.pages import PagesError

    # Un nombre que no es de un preview (la web del estudio, otro proyecto) no se borra nunca.
    with respx.mock(assert_all_mocked=True):
        client = PagesClient("t", ACCOUNT)
        with pytest.raises(PagesError, match="jv-"):
            client.delete_project(name)


# --- compilación remota (servicio builder) ------------------------------------------------


@pytest.fixture
def builder_token(settings):
    settings.BUILDER_TOKEN = "tok-del-builder"


def test_compile_remote_ok(tmp_path, builder_token):
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "flow.json").write_text("{}")
    with respx.mock() as mock:
        route = mock.post("http://builder:8787/build").respond(200, json={"ok": True, "log": "OK"})
        out = compile_remote(ServiceKind.BOT_WHATSAPP, tmp_path, "http://builder:8787")
    assert out == tmp_path / "dist" / "flow.json"
    assert json.loads(route.calls[0].request.content) == {"kind": "bot_whatsapp", "dir": str(tmp_path)}
    assert route.calls[0].request.headers["X-Builder-Token"] == "tok-del-builder"


def test_compile_remote_sin_token_no_llama_al_builder(tmp_path, settings):
    settings.BUILDER_TOKEN = ""
    with respx.mock(assert_all_called=False) as mock:
        route = mock.post("http://builder:8787/build").respond(200, json={"ok": True, "log": ""})
        with pytest.raises(BuildError, match="BUILDER_TOKEN"):
            compile_remote(ServiceKind.LANDING, tmp_path, "http://builder:8787")
    assert not route.called


def test_compile_remote_falla(tmp_path, builder_token):
    with respx.mock() as mock:
        mock.post("http://builder:8787/build").respond(500, json={"ok": False, "log": "ERROR: content.json no cumple"})
        with pytest.raises(BuildError, match="no cumple"):
            compile_remote(ServiceKind.LANDING, tmp_path, "http://builder:8787")


def test_compile_remote_sin_builder(tmp_path, builder_token):
    with respx.mock() as mock:
        mock.post("http://builder:8787/build").mock(side_effect=httpx.ConnectError("sin red"))
        with pytest.raises(BuildError, match="builder"):
            compile_remote(ServiceKind.LANDING, tmp_path, "http://builder:8787")


def test_default_compile_usa_builder_configurado(tmp_path, settings, builder_token):
    settings.FACTORY_BUILDER_URL = "http://otro:9000"
    (tmp_path / "out").mkdir()
    with respx.mock() as mock:
        route = mock.post("http://otro:9000/build").respond(200, json={"ok": True, "log": ""})
        assert default_compile(ServiceKind.LANDING, tmp_path) == tmp_path / "out"
    assert route.called


def test_builders_dir_por_defecto(settings):
    del settings.BUILDS_DIR
    assert builder_mod.builds_dir() == Path(settings.BASE_DIR) / "builds"


# --- 5.F2: perfil de marca y red de seguridad ------------------------------------------


PERFIL = {"paleta": ["#C0392B", "#F5E6D3", "#222222"], "tono": "cálido", "estilo_fotos": "", "destacados": [], "palabras_clave": []}


def _landing_ctx(llm):
    return llm.calls[0][1]["lead_context"]


def test_contexto_sin_perfil_ni_instagram_no_trae_las_claves(repo, lead_id, cf):
    builder, llm = make_builder(repo)
    builder.build(ServiceKind.LANDING, lead_id)
    assert "brand_profile" not in _landing_ctx(llm) and "instagram" not in _landing_ctx(llm)


def test_contexto_con_perfil_e_instagram(repo, lead_id, cf):
    repo.leads[lead_id].brand_profile = dict(PERFIL)
    repo.leads[lead_id].instagram = "laespiga"
    builder, llm = make_builder(repo)
    builder.build(ServiceKind.LANDING, lead_id)
    ctx = _landing_ctx(llm)
    assert ctx["brand_profile"] == PERFIL and ctx["instagram"] == "laespiga"
    assert ctx["nombre"] == "Panadería La Espiga"


def _build_with(repo, lead_id, mutate):
    content = example("landing")
    mutate(content)
    builder, _ = make_builder(repo, llm=FakeLLMClient(contents={ServiceKind.LANDING: content}))
    d = builder.build(ServiceKind.LANDING, lead_id)
    return Deliverable.objects.get(pk=d.id)


def test_galeria_remota_se_descarta(repo, lead_id, cf):
    def m(c):
        c["galeria"] = [{"src": "/fotos/a.jpg", "alt": "a"}, {"src": "https://otro.example/x.jpg", "alt": "b"}]
    row = _build_with(repo, lead_id, m)
    assert "galeria" not in row.content and row.error == ""


def test_galeria_local_se_conserva(repo, lead_id, cf):
    galeria = [{"src": "/fotos/a.jpg", "alt": "a"}, {"src": "/fotos/b/c.webp", "alt": "b"}]
    row = _build_with(repo, lead_id, lambda c: c.update(galeria=galeria))
    assert row.content["galeria"] == galeria


def test_paleta_completa_colores_invalidos(repo, lead_id, cf):
    repo.leads[lead_id].brand_profile = dict(PERFIL)
    row = _build_with(repo, lead_id, lambda c: c.update(colores={"primario": "[COMPLETAR]", "secundario": "rojo"}))
    assert row.content["colores"] == {"primario": "#C0392B", "secundario": "#F5E6D3"}
    assert row.error == ""


def test_paleta_completa_colores_faltantes(repo, lead_id, cf):
    repo.leads[lead_id].brand_profile = dict(PERFIL)
    row = _build_with(repo, lead_id, lambda c: c.pop("colores"))
    assert row.content["colores"] == {"primario": "#C0392B", "secundario": "#F5E6D3"}


def test_paleta_no_pisa_colores_validos(repo, lead_id, cf):
    repo.leads[lead_id].brand_profile = dict(PERFIL)
    row = _build_with(repo, lead_id, lambda c: c.update(colores={"primario": "#112233", "secundario": "#445566"}))
    assert row.content["colores"] == {"primario": "#112233", "secundario": "#445566"}


def test_paleta_con_menos_de_dos_colores_no_se_usa(repo, lead_id, cf):
    repo.leads[lead_id].brand_profile = {**PERFIL, "paleta": ["#C0392B"]}
    row = _build_with(repo, lead_id, lambda c: c.update(colores={"primario": "[COMPLETAR]", "secundario": "#445566"}))
    assert row.content["colores"]["primario"] == "[COMPLETAR]"
