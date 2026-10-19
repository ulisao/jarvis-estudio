"""8.Q — Integración Fase 8: `/ig` → `/armar landing` en modo HTML (Sonnet escribe la página).

Telegram (webhook) → `/ig` (Apify y CDN mockeados con respx, `DjangoInstagramPhotoStore` real) →
`/armar landing` → `TemplateServiceBuilder` real en `LANDING_MODO="html"` → validador real
(`validate_landing_html`) → Cloudflare Pages mockeado. El LLM es `FakeLLMClient` (HTML a medida
por test); un test usa el `AnthropicLLMClient` real con streaming SSE mockeado para el costo.

`assert_all_mocked=True`: cualquier request sin ruta falla. Nada sale a la red.
"""

from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest

from apps.factory import landing_html
from apps.leads.instagram import RUN_SYNC_URL
from apps.leads.models import Lead as LeadModel
from conftest import (
    MESSAGES,
    as_incoming,
    content_fixture,
    last_sent,
    make_panaderia,
    owner_callback,
    owner_command,
    post_webhook,
)
from core.contracts import registry
from core.contracts.fakes import FakeLLMClient, minimal_landing_html
from core.contracts.types import BrandProfile, DeliverableStatus, ServiceKind
from core.costs.models import ApiCost

from apps.factory.models import Deliverable

pytestmark = pytest.mark.django_db

CDN = "https://scontent.cdninstagram.example"
USUARIO = "cafe.eltrigal"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 64 + b"\xff\xd9"
# post i -> (extensión, content-type, bytes): 0 PNG, 1 JPEG, 2 PNG, 3 JPEG
IMAGES = [("png", "image/png", PNG + b"0"), ("jpg", "image/jpeg", JPG), ("png", "image/png", PNG + b"2"), ("jpg", "image/jpeg", JPG)]


@pytest.fixture
def html_world(factory_ports, telegram, cloudflare, http_mock, settings, tmp_path):
    """Puertos reales + modo HTML + IG real (mockeado) + `inspo/` mínimo en tmp."""
    settings.LANDING_MODO = "html"
    settings.APIFY_TOKEN = "apify-e2e-token"
    settings.MEDIA_ROOT = tmp_path / "media"
    inspo = tmp_path / "inspo"
    inspo.mkdir()
    (inspo / "ref.png").write_bytes(PNG)
    temas = ("oscuro", "editorial", "calido", "color", "profesional", "tipografico")
    (inspo / "ESTILOS.md").write_text(
        "\n".join(f"## Tema ({t!r})\n- `ref.png`\n".replace("'", "`") for t in temas), encoding="utf-8"
    )
    settings.INSPO_DIR = inspo
    settings.JARVIS_PORTS = {
        **settings.JARVIS_PORTS,
        "instagram_source": "apps.leads.instagram.ApifyInstagramSource",
        "instagram_photo_store": "apps.leads.instagram_photos.DjangoInstagramPhotoStore",
    }
    registry.reset()
    http_mock.post(RUN_SYNC_URL).mock(
        return_value=httpx.Response(
            200,
            json=[
                {
                    "username": USUARIO,
                    "biography": "Cafetería de especialidad",
                    "followersCount": 980,
                    "private": False,
                    "latestPosts": [
                        {"displayUrl": f"{CDN}/p{i}.{ext}", "caption": f"Post {i}", "type": "Image"}
                        for i, (ext, _c, _d) in enumerate(IMAGES)
                    ],
                }
            ],
        )
    )
    for i, (ext, ctype, data) in enumerate(IMAGES):
        http_mock.get(f"{CDN}/p{i}.{ext}").mock(
            return_value=httpx.Response(200, content=data, headers={"content-type": ctype})
        )
    return http_mock


def use_llm(fake: FakeLLMClient):
    """Enchufa el fake como `llm_client` (el resto de los puertos sigue real)."""
    ctx = registry.override("llm_client", fake)
    ctx.__enter__()
    return ctx


@pytest.fixture
def llm(html_world):
    """Fábrica: `llm(landing_htmls=[...], ...)` instala un `FakeLLMClient` con brand de IG."""
    contexts = []

    def make(**kwargs: Any) -> FakeLLMClient:
        kwargs.setdefault(
            "brand",
            BrandProfile(
                paleta=["#C8742B", "#F5E6D0"],
                estilo_fotos="luz cálida",
                tono="cercano",
                destacados=["café"],
                palabras_clave=["café"],
                fotos_utiles=[2, 0],
            ),
        )
        # Contenido válido para el respaldo a plantilla (el fake por schema no cumple el `const` de version).
        text = content_fixture("landing_sonnet.json")["content"][0]["text"]
        kwargs.setdefault("contents", {ServiceKind.LANDING: json.loads(text)})
        fake = FakeLLMClient(**kwargs)
        contexts.append(use_llm(fake))
        return fake

    yield make
    for ctx in reversed(contexts):
        ctx.__exit__(None, None, None)


def set_cafe(lead_id: int) -> None:
    LeadModel.objects.filter(pk=lead_id).update(rubro="Cafetería")


def ig(client, lead_id: int) -> None:
    assert post_webhook(client, owner_command(f"/ig {lead_id} @{USUARIO}")).status_code == 200


def armar_landing(client, telegram, lead_id: int) -> dict[str, Any]:
    assert post_webhook(client, owner_command(f"/armar landing {lead_id}")).status_code == 200
    confirmation = last_sent(telegram)
    rows = confirmation["reply_markup"]["inline_keyboard"]
    ok = next(b for row in rows for b in row if b["callback_data"].startswith("armar:ok:"))
    before = len(telegram.of("sendMessage"))
    assert post_webhook(client, owner_callback(ok["callback_data"], as_incoming(confirmation))).status_code == 200
    replies = telegram.of("sendMessage")[before:]
    assert len(replies) == 1
    return replies[0]


def html_calls(fake: FakeLLMClient) -> list[dict[str, Any]]:
    return [kw for name, kw in fake.calls if name == "generate_landing_html"]


def page_with(srcs: list[str], *, extra: str = "") -> str:
    return minimal_landing_html(srcs, "Café El Trigal").replace("</body>", f"{extra}</body>")


def published_texts(cloudflare) -> list[str]:
    return cloudflare.uploaded_texts()


def assert_published(cloudflare, d: Deliverable) -> None:
    assert d.preview_url.startswith("https://") and d.preview_url.endswith(".pages.dev")
    assert cloudflare.deploy_route.call_count == 1
    assert not any("[COMPLETAR]" in t for t in published_texts(cloudflare) if "<html" in t.lower())


def assert_plantilla(factory_ports) -> None:
    """Un solo build y es el de la plantilla: `content.json` junto a la salida compilada (stub)."""
    (site,) = builds(factory_ports)
    assert (site.parent / "content.json").is_file()
    assert (site / "index.html").read_text(encoding="utf-8").endswith("</html>")
    assert not (site / "fotos").exists()


def builds(factory_ports) -> list[Path]:
    return sorted(Path(factory_ports.BUILDS_DIR).glob("*/out"))


# --- 1: con IG ----------------------------------------------------------------------------


def test_con_ig_el_build_lleva_las_fotos_de_ig_y_el_html_validado(
    html_world, llm, factory_ports, telegram, cloudflare, client
):
    for port in ("lead_repository", "notifier", "service_builder", "instagram_source", "instagram_photo_store"):
        assert not registry.is_fake(port), port
    fake = llm(landing_htmls=[page_with(["fotos/ig/02.png", "fotos/ig/00.png"])], landing_usd=0.31)
    lead_id = make_panaderia()
    set_cafe(lead_id)
    ig(client, lead_id)

    final = armar_landing(client, telegram, lead_id)
    assert "Borrador" in final["text"] and "No se mandó nada al cliente" in final["text"]

    # El LLM recibió exactamente las fotos útiles (en orden) y referencias de inspo/.
    (call,) = html_calls(fake)
    assert call["srcs"] == ["fotos/ig/02.png", "fotos/ig/00.png"]
    assert call["n_referencias"] > 0 and call["previous_error"] is None
    assert call["model"] == "sonnet"

    # Build: index.html con noindex + las fotos de IG copiadas (solo las usadas), mismos bytes.
    (site,) = builds(factory_ports)
    index = (site / "index.html").read_text(encoding="utf-8")
    assert 'name="robots" content="noindex' in index
    assert (site / "fotos" / "ig" / "02.png").read_bytes() == IMAGES[2][2]
    assert (site / "fotos" / "ig" / "00.png").read_bytes() == IMAGES[0][2]
    assert sorted(p.name for p in (site / "fotos" / "ig").iterdir()) == ["00.png", "02.png"]
    assert "X-Robots-Tag: noindex" in (site / "_headers").read_text(encoding="utf-8")

    # Deliverable + preview publicado (con noindex y las fotos subidas).
    d = Deliverable.objects.get()
    assert (d.lead_id, d.kind, d.estado) == (lead_id, "landing", DeliverableStatus.BORRADOR.value)
    assert d.content["modo"] == "html" and d.content["fotos"] == ["fotos/ig/02.png", "fotos/ig/00.png"]
    assert d.error == "" and d.modelo == "sonnet" and not d.modelo_economico
    assert_published(cloudflare, d)
    assert d.preview_url in final["text"].replace("\\", "")
    assert "X-Robots-Tag: noindex" in cloudflare.deployments[0].content.decode("utf-8", "replace")
    assert any('name="robots" content="noindex' in t for t in published_texts(cloudflare))
    assert len(cloudflare.uploaded_texts()) >= 3


# --- 2: sin IG -> stock del sub-rubro ----------------------------------------------------


def test_sin_ig_usa_el_stock_del_subrubro_cafe(html_world, llm, factory_ports, telegram, cloudflare, client):
    fake = llm()  # HTML por defecto: mínimo válido con un <img> por src
    lead_id = make_panaderia()
    set_cafe(lead_id)

    armar_landing(client, telegram, lead_id)

    manifest = landing_html.load_manifest()
    assert landing_html.resolve_juego(landing_html.resolve_rubro("Cafetería", manifest), "Cafetería", manifest) == "cafe"
    (call,) = html_calls(fake)
    assert call["srcs"] and all(re.fullmatch(r"fotos/cafe/(hero|[1-6])\.webp", s) for s in call["srcs"])
    assert call["n_referencias"] > 0
    (site,) = builds(factory_ports)
    for src in call["srcs"]:
        assert (site / src).is_file(), src
    assert not (site / "fotos" / "ig").exists()
    d = Deliverable.objects.get()
    assert d.content["modo"] == "html" and d.content["fotos"] == call["srcs"]
    assert_published(cloudflare, d)


# --- 3: HTML inválido una vez -> reintento --------------------------------------------------


def test_html_invalido_una_vez_reintenta_con_previous_error_y_publica_el_segundo(
    html_world, llm, factory_ports, telegram, cloudflare, client
):
    malo = page_with(["fotos/ig/02.png", "fotos/ig/00.png"], extra="<p>Teléfono: [COMPLETAR]</p>")
    bueno = page_with(["fotos/ig/02.png", "fotos/ig/00.png"], extra="<p>Abrimos todos los días</p>")
    fake = llm(landing_htmls=[malo, bueno])
    lead_id = make_panaderia()
    set_cafe(lead_id)
    ig(client, lead_id)

    final = armar_landing(client, telegram, lead_id)

    first, second = html_calls(fake)
    assert first["previous_error"] is None
    assert "[COMPLETAR]" in second["previous_error"]
    d = Deliverable.objects.get()
    assert d.content["modo"] == "html" and d.nota == "" and d.error == ""
    (site,) = builds(factory_ports)
    assert "Abrimos todos los días" in (site / "index.html").read_text(encoding="utf-8")
    assert_published(cloudflare, d)
    assert "Borrador" in final["text"]


# --- 4: inválido dos veces -> respaldo a plantilla ------------------------------------------


def test_html_invalido_dos_veces_cae_a_plantilla_con_nota_y_preview(
    html_world, llm, factory_ports, telegram, cloudflare, client
):
    malo = page_with(["fotos/ig/02.png"], extra="<p>[COMPLETAR]</p>")
    fake = llm(landing_htmls=[malo])  # el último se repite: falla las dos veces
    lead_id = make_panaderia()
    ig(client, lead_id)

    final = armar_landing(client, telegram, lead_id)

    assert len(html_calls(fake)) == 2
    d = Deliverable.objects.get()
    assert "plantilla" in d.nota and "[COMPLETAR]" in d.nota
    assert d.content.get("modo") != "html"
    assert d.content["nombre"] == "Panadería El Trigal"  # content.json de la plantilla (fake desde el schema)
    assert_published(cloudflare, d)
    assert "Borrador" in final["text"]
    # La compilación de la plantilla corrió (y el HTML malo nunca se escribió).
    assert_plantilla(factory_ports)
    assert all("[COMPLETAR]" not in (b / "index.html").read_text(encoding="utf-8") for b in builds(factory_ports))


# --- 5: sin presupuesto Sonnet -> plantilla ---------------------------------------------------


def test_sin_presupuesto_de_sonnet_cae_a_plantilla(html_world, llm, factory_ports, telegram, cloudflare, client):
    fake = llm(landing_budget_exceeded=True)
    lead_id = make_panaderia()

    final = armar_landing(client, telegram, lead_id)

    assert html_calls(fake) == []
    d = Deliverable.objects.get()
    assert "plantilla" in d.nota and d.content.get("modo") != "html"
    assert_plantilla(factory_ports)
    assert_published(cloudflare, d)
    assert "Borrador" in final["text"]


# --- 6: HTML truncado cuenta como inválido ---------------------------------------------------


def test_html_truncado_sin_cierre_es_invalido_y_se_reintenta(html_world, llm, factory_ports, telegram, cloudflare, client):
    entero = page_with(["fotos/ig/02.png", "fotos/ig/00.png"])
    truncado = entero[: entero.rindex("</html>")]
    fake = llm(landing_htmls=[truncado, entero])
    lead_id = make_panaderia()
    ig(client, lead_id)

    armar_landing(client, telegram, lead_id)

    first, second = html_calls(fake)
    assert "incompleto" in second["previous_error"] and "</html>" in second["previous_error"]
    d = Deliverable.objects.get()
    assert d.content["modo"] == "html"
    (site,) = builds(factory_ports)
    assert (site / "index.html").read_text(encoding="utf-8").rstrip().endswith("</html>")
    assert_published(cloudflare, d)


def test_html_truncado_dos_veces_cae_a_plantilla(html_world, llm, factory_ports, telegram, cloudflare, client):
    entero = page_with(["fotos/ig/02.png"])
    fake = llm(landing_htmls=[entero[: entero.rindex("</html>")]])
    lead_id = make_panaderia()
    ig(client, lead_id)

    armar_landing(client, telegram, lead_id)

    assert len(html_calls(fake)) == 2
    d = Deliverable.objects.get()
    assert "plantilla" in d.nota and "</html>" in d.nota
    assert_published(cloudflare, d)


# --- 7: ningún [COMPLETAR] llega a lo publicado ------------------------------------------------


def test_ningun_completar_en_lo_publicado(html_world, llm, factory_ports, telegram, cloudflare, client):
    llm(landing_htmls=[page_with(["fotos/ig/02.png", "fotos/ig/00.png"])])
    lead_id = make_panaderia()
    ig(client, lead_id)

    armar_landing(client, telegram, lead_id)

    htmls = [t for t in published_texts(cloudflare) if "<html" in t.lower()]
    assert htmls and all("[COMPLETAR]" not in t for t in htmls)
    (site,) = builds(factory_ports)
    assert "[COMPLETAR]" not in (site / "index.html").read_text(encoding="utf-8")


# --- 8: costo registrado con el cliente real (Sonnet por streaming SSE) ---------------------


def sse(html: str, usage: dict[str, int]) -> str:
    def ev(name: str, data: dict[str, Any]) -> str:
        return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

    return (
        ev("message_start", {"type": "message_start", "message": {
            "id": "msg_e2e", "type": "message", "role": "assistant", "model": "claude-test", "content": [],
            "stop_reason": None, "stop_sequence": None, "usage": {**usage, "output_tokens": 1}}})
        + ev("content_block_start", {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}})
        + ev("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": html}})
        + ev("content_block_stop", {"type": "content_block_stop", "index": 0})
        + ev("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                               "usage": {"output_tokens": usage["output_tokens"]}})
        + ev("message_stop", {"type": "message_stop"})
    )


def test_costo_real_registrado_con_el_cliente_anthropic(html_world, factory_ports, telegram, cloudflare, client, settings):
    from core import costs

    settings.JARVIS_PORTS = {**settings.JARVIS_PORTS, "llm_client": "apps.llm.client.AnthropicLLMClient"}
    registry.reset()
    srcs_seen: list[list[str]] = []

    def stream(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["model"] == "claude-sonnet-5" and body.get("stream") is True
        blocks = body["messages"][0]["content"]
        assert sum(1 for b in blocks if b.get("type") == "image") >= 2  # fotos + referencias
        page = minimal_landing_html([f"fotos/cafe/{n}.webp" for n in ("hero", "1", "2")], "Café El Trigal")
        srcs_seen.append([])
        usage = {"input_tokens": 9000, "output_tokens": 7000, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
        return httpx.Response(200, content=sse(f"```html\n{page}\n```", usage), headers={"content-type": "text/event-stream"})

    route = html_world.post(MESSAGES).mock(side_effect=stream)
    lead_id = make_panaderia()
    set_cafe(lead_id)

    armar_landing(client, telegram, lead_id)

    assert route.call_count == 1
    d = Deliverable.objects.get()
    assert d.content["modo"] == "html" and d.modelo == "sonnet"
    (cost,) = ApiCost.objects.filter(proveedor="anthropic")
    assert cost.metadata["modelo"] == "sonnet" and cost.usd > Decimal("0")
    assert cost.usd == costs.month_total() < Decimal("0.50")  # dentro del estimado de /armar
    assert_published(cloudflare, d)
