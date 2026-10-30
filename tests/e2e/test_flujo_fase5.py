"""5.Q — Integración Fase 5: Instagram → perfil de marca → `/armar landing`.

Telegram (webhook) → `/ig <lead> @usuario` → `analyze_instagram` (Celery eager) →
`ApifyInstagramSource` real (Apify y el CDN de imágenes, mockeados con respx) →
`AnthropicLLMClient.analyze_brand` real (Messages API mockeada) → `brand_profile` en el
lead → `/armar landing <id>` → `TemplateServiceBuilder` real (compilación y Pages
reemplazadas) → `content.json` validado contra `templates_repo/landing/schema.json`.

`assert_all_mocked=True`: cualquier request sin ruta falla. Nada sale a la red.
"""

from __future__ import annotations

import json
import struct
import zlib
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import jsonschema
import pytest

from apps.bot.brief import IG_HINT
from apps.leads.instagram import ESTIMATE_USD as APIFY_PERFIL_USD, RUN_SYNC_URL
from conftest import (
    MESSAGES,
    as_incoming,
    content_fixture,
    ficha_of,
    last_sent,
    make_panaderia,
    owner_callback,
    owner_command,
    post_webhook,
)
from core import costs
from core.contracts import registry
from core.contracts.types import LeadScore, LeadStatus, PlaceData
from core.costs.models import ApiCost

pytestmark = pytest.mark.django_db

CDN = "https://scontent.cdninstagram.example"
USUARIO = "panaderia.eltrigal"
PALETA = ["#C8742B", "#F5E6D0", "#3B2A1E"]
BRAND = {
    "paleta": PALETA,
    "estilo_fotos": "luz cálida, mesadas de madera, pan recién horneado",
    "tono": "cercano y artesanal",
    "destacados": ["pan de campo", "tortas por encargo"],
    "palabras_clave": ["artesanal", "horneado"],
}
USAGE = {"input_tokens": 3200, "output_tokens": 180, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}


def png_bytes(color: tuple[int, int, int] = (200, 116, 43)) -> bytes:
    """PNG válido de 4x4 (sin Pillow)."""

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    raw = b"".join(b"\x00" + bytes(color) * 4 for _ in range(4))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def apify_items(*, private: bool = False, posts: int = 3) -> list[dict[str, Any]]:
    return [
        {
            "username": USUARIO,
            "biography": "Panadería artesanal en Marcos Juárez",
            "followersCount": 1234,
            "private": private,
            "latestPosts": [
                {"displayUrl": f"{CDN}/p{i}.png", "caption": f"Hornada {i}", "type": "Image"} for i in range(posts)
            ],
        }
    ]


def message(text: str) -> dict[str, Any]:
    return {
        "id": "msg_e2e",
        "type": "message",
        "role": "assistant",
        "model": "claude-test",
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "content": [{"type": "text", "text": text}],
        "usage": dict(USAGE),
    }


def landing_text(**overrides: Any) -> str:
    """El content.json de la fixture grabada, con campos pisados (`None` = quitar)."""
    data = json.loads(content_fixture("landing_sonnet.json")["content"][0]["text"])
    for key, value in overrides.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    return json.dumps(data, ensure_ascii=False)


class Sim:
    """Apify + CDN + Anthropic (análisis de marca con Haiku, contenido con Sonnet)."""

    def __init__(self, mock, *, apify: list | None = None, landing: str | None = None) -> None:
        self.brand_requests: list[dict[str, Any]] = []
        self.landing_requests: list[dict[str, Any]] = []
        self.landing_answer = landing if landing is not None else landing_text(colores=None)
        self.apify_route = mock.post(RUN_SYNC_URL).mock(
            return_value=httpx.Response(200, json=apify_items() if apify is None else apify)
        )
        self.image_route = mock.get(url__regex=rf"^{CDN}/.*").mock(
            return_value=httpx.Response(200, content=png_bytes(), headers={"content-type": "image/png"})
        )
        self.anthropic = mock.post(MESSAGES).mock(side_effect=self._messages)

    def _messages(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if "haiku" in body["model"]:
            self.brand_requests.append(body)
            return httpx.Response(200, json=message(json.dumps(BRAND)))
        self.landing_requests.append(body)
        return httpx.Response(200, json=message(self.landing_answer))


@pytest.fixture
def world(factory_ports, telegram, cloudflare, http_mock, settings):
    settings.APIFY_TOKEN = "apify-e2e-token"
    settings.JARVIS_PORTS = {**settings.JARVIS_PORTS, "instagram_source": "apps.leads.instagram.ApifyInstagramSource"}
    registry.reset()
    return http_mock


def ig(client, lead_id: int, usuario: str = f"@{USUARIO}") -> None:
    assert post_webhook(client, owner_command(f"/ig {lead_id} {usuario}")).status_code == 200


def armar_landing(client, telegram, lead_id: int) -> dict[str, Any]:
    """`/armar landing <id>` (sin `#`) + clic en "Sí, armar". Devuelve el aviso final."""
    assert post_webhook(client, owner_command(f"/armar landing {lead_id}")).status_code == 200
    confirmation = last_sent(telegram)
    rows = confirmation["reply_markup"]["inline_keyboard"]
    ok = next(b for row in rows for b in row if b["callback_data"].startswith("armar:ok:"))
    before = len(telegram.of("sendMessage"))
    assert post_webhook(client, owner_callback(ok["callback_data"], as_incoming(confirmation))).status_code == 200
    replies = telegram.of("sendMessage")[before:]
    assert len(replies) == 1
    return replies[0]


def written_content(factory_ports) -> dict[str, Any]:
    (path,) = Path(factory_ports.BUILDS_DIR).rglob("content.json")
    return json.loads(path.read_text(encoding="utf-8"))


def assert_valid(content: dict[str, Any]) -> None:
    from django.conf import settings

    path = settings.BASE_DIR / "templates_repo" / "landing" / "schema.json"
    jsonschema.Draft7Validator(json.loads(path.read_text(encoding="utf-8"))).validate(content)


# --- 1 y 2: /ig y después /armar landing ------------------------------------------------


def test_ig_guarda_el_perfil_y_armar_landing_lo_usa(world, factory_ports, telegram, client):
    for port in ("lead_repository", "llm_client", "notifier", "service_builder", "instagram_source"):
        assert not registry.is_fake(port), port
    assert type(registry.get_instagram_source()).__name__ == "ApifyInstagramSource"
    sim = Sim(
        world,
        landing=landing_text(
            colores=None,
            diseno={"hero": "dividido", "servicios": "lista", "tipografia": "calida", "estilo": "neon"},
            galeria=[{"src": f"{CDN}/p0.png", "alt": "pan"}],
        ),
    )
    lead_id = make_panaderia()

    # 1. /ig: encola el análisis (eager) y responde con el perfil.
    ig(client, lead_id)
    sent = telegram.of("sendMessage")
    assert "Analizando @panaderia.eltrigal" in sent[0]["text"]
    result = sent[-1]["text"]
    assert "Perfil de marca" in result and "Panadería El Trigal" in result
    assert all(color in result for color in PALETA)
    assert "cercano y artesanal" in result  # tono
    assert f"/armar landing {lead_id}" in result

    lead = registry.get_lead_repository().get(lead_id)
    assert lead.instagram == USUARIO
    assert lead.brand_profile["paleta"] == PALETA and lead.brand_profile["tono"] == "cercano y artesanal"

    # Apify (1 corrida con el token en el header) + 3 imágenes + 1 análisis Haiku con las 3 fotos.
    assert sim.apify_route.call_count == 1
    apify_request = sim.apify_route.calls[0].request
    assert apify_request.headers["authorization"] == "Bearer apify-e2e-token"
    assert json.loads(apify_request.content) == {"usernames": [USUARIO]}
    assert sim.image_route.call_count == 3
    (brand_request,) = sim.brand_requests
    blocks = brand_request["messages"][0]["content"]
    assert [b["type"] for b in blocks].count("image") == 3
    assert "Panadería artesanal en Marcos Juárez" in json.dumps(blocks, ensure_ascii=False)

    # Costos: una fila de apify y una de anthropic (analyze_brand), dentro del presupuesto.
    (apify,) = ApiCost.objects.filter(proveedor="apify")
    (haiku,) = ApiCost.objects.filter(proveedor="anthropic")
    assert apify.usd == costs.to_usd(APIFY_PERFIL_USD) and apify.metadata["status"] == "ok"
    assert haiku.concepto == "analyze_brand" and haiku.metadata["modelo"] == "haiku" and haiku.usd > 0
    assert costs.month_total() == apify.usd + haiku.usd < Decimal("0.05")

    # 2. /armar landing <id>: el pedido de contenido lleva el perfil de marca.
    final = armar_landing(client, telegram, lead_id)
    assert "Borrador" in final["text"]
    (req,) = sim.landing_requests
    assert req["model"] == "claude-sonnet-5"
    ficha = ficha_of(req)
    assert ficha["instagram"] == USUARIO
    assert ficha["brand_profile"]["paleta"] == PALETA and ficha["brand_profile"]["tono"] == "cercano y artesanal"

    # content.json: colores de la paleta (el modelo no los puso), sin galería remota,
    # diseno sin el valor inválido, y válido contra el schema de la plantilla.
    content = written_content(factory_ports)
    assert content["colores"] == {"primario": PALETA[0], "secundario": PALETA[1]}
    assert "galeria" not in content
    assert content["diseno"] == {"hero": "dividido", "servicios": "lista", "tipografia": "calida"}
    assert_valid(content)

    # El mes: apify + haiku (análisis) + sonnet (landing).
    assert ApiCost.objects.filter(proveedor="anthropic").count() == 2


def test_colores_validos_del_modelo_no_se_pisan_con_la_paleta(world, factory_ports, telegram, client):
    sim = Sim(world, landing=landing_text(colores={"primario": "#112233", "secundario": "#445566"}))
    lead_id = make_panaderia()
    ig(client, lead_id)
    armar_landing(client, telegram, lead_id)
    assert len(sim.landing_requests) == 1
    assert written_content(factory_ports)["colores"] == {"primario": "#112233", "secundario": "#445566"}


# --- 3: sin Instagram todo sigue igual --------------------------------------------------


def test_sin_instagram_armar_landing_no_manda_perfil(world, factory_ports, telegram, client):
    sim = Sim(world, landing=landing_text())
    lead_id = make_panaderia()
    armar_landing(client, telegram, lead_id)
    (req,) = sim.landing_requests
    ficha = ficha_of(req)
    assert "brand_profile" not in ficha and "instagram" not in ficha
    assert sim.apify_route.call_count == 0 and not ApiCost.objects.filter(proveedor="apify").exists()
    content = written_content(factory_ports)
    assert content["colores"] == {"primario": "#7a4a1e", "secundario": "#f2c14e"}  # los del modelo
    assert_valid(content)


# --- 4: cuenta privada ------------------------------------------------------------------


def test_cuenta_privada_avisa_guarda_el_usuario_y_armar_sigue_andando(world, factory_ports, telegram, client):
    sim = Sim(world, apify=apify_items(private=True), landing=landing_text())
    lead_id = make_panaderia()
    ig(client, lead_id)
    text = last_sent(telegram)["text"]
    assert "cuenta privada" in text and "quedó guardado" in text
    lead = registry.get_lead_repository().get(lead_id)
    assert lead.instagram == USUARIO and lead.brand_profile == {}
    assert sim.image_route.call_count == 0 and sim.brand_requests == []
    (apify,) = ApiCost.objects.filter(proveedor="apify")  # Apify cobra igual
    assert apify.metadata["status"] == "private"
    assert not ApiCost.objects.filter(proveedor="anthropic").exists()

    armar_landing(client, telegram, lead_id)
    (req,) = sim.landing_requests
    ficha = ficha_of(req)
    assert ficha["instagram"] == USUARIO and "brand_profile" not in ficha
    assert_valid(written_content(factory_ports))


# --- 5: no existe, usuario inválido, presupuesto ----------------------------------------


def test_cuenta_inexistente_avisa_y_deja_el_usuario(world, telegram, client):
    sim = Sim(world, apify=[])
    lead_id = make_panaderia()
    ig(client, lead_id)
    assert "No encontré la cuenta @panaderia.eltrigal" in last_sent(telegram)["text"]
    lead = registry.get_lead_repository().get(lead_id)
    assert lead.instagram == USUARIO and lead.brand_profile == {}
    assert sim.image_route.call_count == 0 and sim.brand_requests == []
    (apify,) = ApiCost.objects.filter(proveedor="apify")
    assert apify.metadata["status"] == "not_found"


def test_usuario_invalido_no_llama_a_nadie_ni_cuesta(world, telegram, client):
    sim = Sim(world)
    lead_id = make_panaderia()
    ig(client, lead_id, "https://instagram.com/p/XYZ123/")
    text = last_sent(telegram)["text"]
    assert "no parece un usuario de Instagram" in text and "No se gastó nada" in text
    assert sim.apify_route.call_count == 0 and sim.anthropic.call_count == 0
    assert not ApiCost.objects.exists()
    assert registry.get_lead_repository().get(lead_id).instagram == ""


def test_apify_sin_presupuesto_no_hace_la_request(world, telegram, client, settings):
    sim = Sim(world)
    lead_id = make_panaderia()
    # Apify se rige solo por su tope propio (12.0): agotarlo corta la request.
    costs.track("apify", "relleno", float(settings.APIFY_TOPE_MENSUAL_USD) + 1)
    ig(client, lead_id)
    assert "Sin presupuesto este mes" in last_sent(telegram)["text"]
    assert sim.apify_route.call_count == 0 and sim.anthropic.call_count == 0
    assert ApiCost.objects.filter(proveedor="apify").count() == 1  # solo el relleno
    assert registry.get_lead_repository().get(lead_id).instagram == USUARIO  # quedó guardado


# --- 6: tip de /ig en el brief ----------------------------------------------------------


def seed_sugerido(nombre: str, score: int, place: str) -> int:
    repo = registry.get_lead_repository()
    lead = repo.upsert_from_place(PlaceData(place_id=place, nombre=nombre, rubro="ferretería", localidad="Marcos Juárez"))
    repo.save_score(lead.id, LeadScore(lead_id=lead.id, score=score, motivo="sin web", servicio_sugerido="landing"))
    repo.set_status(lead.id, LeadStatus.SUGERIDO)
    return lead.id


def test_el_brief_muestra_el_tip_de_ig_una_sola_vez(real_ports, telegram, http_mock):
    from apps.bot.tasks import daily_brief

    seed_sugerido("Ferretería La Tuerca", 88, "p1")
    seed_sugerido("Ferretería El Tornillo", 70, "p2")
    assert daily_brief() is not None
    text = telegram.of("sendMessage")[-1]["text"]
    assert text.count(IG_HINT) == 1  # dos leads sin Instagram, un solo tip
    assert "/ig <id> @usuario" in text


def test_el_brief_no_muestra_el_tip_si_todos_tienen_instagram(real_ports, telegram, http_mock):
    from apps.bot.tasks import daily_brief

    for i, nombre in enumerate(("Ferretería La Tuerca", "Ferretería El Tornillo")):
        lead_id = seed_sugerido(nombre, 80 - i, f"p{i}")
        registry.get_lead_repository().set_instagram(lead_id, f"ferre{i}")
    assert daily_brief() is not None
    assert IG_HINT not in telegram.of("sendMessage")[-1]["text"]
