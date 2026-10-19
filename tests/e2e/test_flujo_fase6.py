"""6.Q — Integración Fase 6: `/ig` guarda las fotos → `/armar landing` arma con tema y fotos de IG.

Telegram (webhook) → `/ig` → `ApifyInstagramSource` real (Apify y CDN mockeados con respx) →
`DjangoInstagramPhotoStore` real (MEDIA_ROOT en tmp_path) → `AnthropicLLMClient.analyze_brand`
real (Haiku mockeado, devuelve `fotos_utiles`) → `/armar landing` → `TemplateServiceBuilder` real
(compilación de Node reemplazada, como en Fase 5) → `content.json` validado contra el schema.

`assert_all_mocked=True`: cualquier request sin ruta falla. Nada sale a la red.
"""

from __future__ import annotations

import json
import shutil
import struct
import subprocess
import zlib
from pathlib import Path
from typing import Any

import httpx
import jsonschema
import pytest

from apps.leads.instagram import RUN_SYNC_URL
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
from core.contracts.types import ServiceKind

pytestmark = pytest.mark.django_db

CDN = "https://scontent.cdninstagram.example"
USUARIO = "cafe.eltrigal"
PALETA = ["#C8742B", "#F5E6D0", "#3B2A1E"]
USAGE = {"input_tokens": 3200, "output_tokens": 180, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
LANDING_DIR = Path(__file__).resolve().parents[2] / "templates_repo" / "landing"


def png_bytes(color: tuple[int, int, int] = (200, 116, 43)) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    raw = b"".join(b"\x00" + bytes(color) * 4 for _ in range(4))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def jpeg_bytes() -> bytes:
    """Cabecera JPEG mínima: alcanza para la detección por magic bytes (sin Pillow no se decodifica)."""
    return b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 64 + b"\xff\xd9"


# post i → (extensión de la URL, content-type, bytes): 0 PNG, 1 JPEG, 2 PNG, 3 JPEG
IMAGES = [
    ("png", "image/png", png_bytes((200, 116, 43))),
    ("jpg", "image/jpeg", jpeg_bytes()),
    ("png", "image/png", png_bytes((10, 90, 160))),
    ("jpg", "image/jpeg", jpeg_bytes()),
]


def apify_items() -> list[dict[str, Any]]:
    return [
        {
            "username": USUARIO,
            "biography": "Cafetería de especialidad en Marcos Juárez",
            "followersCount": 980,
            "private": False,
            "latestPosts": [
                {"displayUrl": f"{CDN}/p{i}.{ext}", "caption": f"Post {i}", "type": "Image"}
                for i, (ext, _ctype, _data) in enumerate(IMAGES)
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
    data["rubro"] = "cafetería"
    for key, value in overrides.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    return json.dumps(data, ensure_ascii=False)


class Sim:
    """Apify + CDN + Anthropic (Haiku: análisis de marca; Sonnet: contenido)."""

    def __init__(self, mock, *, fotos_utiles: Any = (2, 0), landing: str | None = None) -> None:
        self.brand_requests: list[dict[str, Any]] = []
        self.landing_requests: list[dict[str, Any]] = []
        self.brand = {
            "paleta": PALETA,
            "estilo_fotos": "luz cálida, tazas, barra de madera",
            "tono": "cercano",
            "destacados": ["café de especialidad"],
            "palabras_clave": ["café", "especialidad"],
            "fotos_utiles": list(fotos_utiles) if isinstance(fotos_utiles, (list, tuple)) else fotos_utiles,
        }
        self.landing_answer = landing if landing is not None else landing_text(
            colores=None, diseno={"tema": "editorial"}
        )
        self.apify_route = mock.post(RUN_SYNC_URL).mock(return_value=httpx.Response(200, json=apify_items()))
        for i, (ext, ctype, data) in enumerate(IMAGES):
            mock.get(f"{CDN}/p{i}.{ext}").mock(
                return_value=httpx.Response(200, content=data, headers={"content-type": ctype})
            )
        self.anthropic = mock.post(MESSAGES).mock(side_effect=self._messages)

    def _messages(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if "haiku" in body["model"]:
            self.brand_requests.append(body)
            return httpx.Response(200, json=message(json.dumps(self.brand)))
        self.landing_requests.append(body)
        return httpx.Response(200, json=message(self.landing_answer))


@pytest.fixture
def world(factory_ports, telegram, cloudflare, http_mock, settings, tmp_path):
    settings.APIFY_TOKEN = "apify-e2e-token"
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.JARVIS_PORTS = {
        **settings.JARVIS_PORTS,
        "instagram_source": "apps.leads.instagram.ApifyInstagramSource",
        "instagram_photo_store": "apps.leads.instagram_photos.DjangoInstagramPhotoStore",
    }
    registry.reset()
    return http_mock


def ig(client, lead_id: int, usuario: str = f"@{USUARIO}") -> None:
    assert post_webhook(client, owner_command(f"/ig {lead_id} {usuario}")).status_code == 200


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


def build_dir(factory_ports) -> Path:
    (path,) = Path(factory_ports.BUILDS_DIR).rglob("content.json")
    return path.parent


def written_content(factory_ports) -> dict[str, Any]:
    return json.loads((build_dir(factory_ports) / "content.json").read_text(encoding="utf-8"))


def assert_valid(content: dict[str, Any]) -> None:
    schema = json.loads((LANDING_DIR / "schema.json").read_text(encoding="utf-8"))
    jsonschema.Draft7Validator(schema).validate(content)


def stored_names(settings, lead_id: int) -> list[str]:
    folder = Path(settings.MEDIA_ROOT) / "instagram" / str(lead_id)
    return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


# --- 1: /ig guarda fotos y el perfil con fotos_utiles ------------------------------------


def test_ig_guarda_las_fotos_por_indice_original_y_el_perfil_con_fotos_utiles(world, telegram, client, settings):
    for port in ("lead_repository", "llm_client", "notifier", "service_builder", "instagram_source", "instagram_photo_store"):
        assert not registry.is_fake(port), port
    sim = Sim(world, fotos_utiles=[2, 0])
    lead_id = make_panaderia()

    ig(client, lead_id)

    # 4 imágenes bajadas y mandadas a Haiku; las 4 guardadas como NN.<ext> (extensión por contenido).
    assert sim.apify_route.call_count == 1
    (brand_request,) = sim.brand_requests
    assert [b["type"] for b in brand_request["messages"][0]["content"]].count("image") == 4
    assert stored_names(settings, lead_id) == ["00.png", "01.jpg", "02.png", "03.jpg"]
    paths = registry.get_instagram_photo_store().instagram_photos(lead_id)
    assert [Path(p).name for p in paths] == ["00.png", "01.jpg", "02.png", "03.jpg"]
    assert Path(paths[0]).read_bytes() == IMAGES[0][2] and Path(paths[1]).read_bytes() == IMAGES[1][2]

    # Perfil guardado con fotos_utiles tal cual (índices originales, orden del modelo).
    lead = registry.get_lead_repository().get(lead_id)
    assert lead.instagram == USUARIO
    assert lead.brand_profile["fotos_utiles"] == [2, 0]
    assert lead.brand_profile["paleta"] == PALETA

    # Telegram: menciona las fotos útiles y no avisa de falla de guardado.
    text = last_sent(telegram)["text"]
    assert "2 fotos sirven para la landing" in text
    assert "Perfil de marca" in text and f"/armar landing {lead_id}" in text


# --- 2: /armar landing usa las fotos de IG, en orden de fotos_utiles, y el tema ----------


def test_armar_landing_copia_las_fotos_de_ig_arma_galeria_y_conserva_el_tema(
    world, factory_ports, telegram, client, settings
):
    sim = Sim(world, fotos_utiles=[2, 0])
    lead_id = make_panaderia()
    ig(client, lead_id)

    final = armar_landing(client, telegram, lead_id)
    assert "Borrador" in final["text"]
    (req,) = sim.landing_requests
    assert req["model"] == "claude-sonnet-5"

    out = build_dir(factory_ports)
    fotos = out / "public" / "fotos" / "ig"
    assert sorted(p.name for p in fotos.iterdir()) == ["00.png", "02.png"]  # solo las útiles
    assert (fotos / "02.png").read_bytes() == IMAGES[2][2] and (fotos / "00.png").read_bytes() == IMAGES[0][2]

    content = written_content(factory_ports)
    assert [g["src"] for g in content["galeria"]] == ["/fotos/ig/02.png", "/fotos/ig/00.png"]  # orden de fotos_utiles
    assert all(g["alt"] for g in content["galeria"])
    assert content["diseno"] == {"tema": "editorial"}
    assert content["rubro"] == "cafetería"  # texto específico, no la clave normalizada
    assert_valid(content)
    # La landing validada tiene un solo content.json y nada remoto del CDN en la galería.
    assert CDN not in json.dumps(content)


# --- 3: LANDING_USAR_FOTOS_IG apagado → stock --------------------------------------------


def test_con_el_setting_apagado_no_hay_galeria_ni_fotos_de_ig(world, factory_ports, telegram, client, settings):
    settings.LANDING_USAR_FOTOS_IG = False
    Sim(world, fotos_utiles=[2, 0])
    lead_id = make_panaderia()
    ig(client, lead_id)
    assert stored_names(settings, lead_id)  # las fotos se guardan igual: es solo el builder el que no las usa

    armar_landing(client, telegram, lead_id)
    content = written_content(factory_ports)
    assert "galeria" not in content
    assert content["diseno"] == {"tema": "editorial"}
    assert not (build_dir(factory_ports) / "public" / "fotos" / "ig").exists()
    assert_valid(content)


# --- 4: sin Instagram / tema inválido ----------------------------------------------------


def test_sin_instagram_no_hay_galeria_y_el_tema_queda_como_lo_dio_el_modelo(
    world, factory_ports, telegram, client, settings
):
    sim = Sim(world, landing=landing_text(diseno={"tema": "calido"}))
    lead_id = make_panaderia()
    armar_landing(client, telegram, lead_id)
    assert sim.apify_route.call_count == 0 and sim.brand_requests == []
    content = written_content(factory_ports)
    assert "galeria" not in content
    assert not (build_dir(factory_ports) / "public" / "fotos" / "ig").exists()
    assert content["diseno"] == {"tema": "calido"}
    assert_valid(content)


def test_sin_diseno_el_contenido_valida_y_la_plantilla_usa_el_default_del_rubro(
    world, factory_ports, telegram, client
):
    Sim(world, landing=landing_text(diseno=None))
    lead_id = make_panaderia()
    armar_landing(client, telegram, lead_id)
    content = written_content(factory_ports)
    assert "diseno" not in content and "galeria" not in content
    assert_valid(content)


@pytest.mark.parametrize("tema", ["neon", "Editorial ", "", None, 3])
def test_un_tema_invalido_del_modelo_se_descarta_en_el_postprocess(world, factory_ports, telegram, client, tema):
    Sim(world, landing=landing_text(diseno={"tema": tema, "hero": "dividido"}))
    lead_id = make_panaderia()
    armar_landing(client, telegram, lead_id)
    content = written_content(factory_ports)
    assert "tema" not in content.get("diseno", {})
    assert content["diseno"] == {"hero": "dividido"}
    assert_valid(content)


# --- 5: modo limpio -----------------------------------------------------------------------


def test_los_completar_quedan_listados_en_el_entregable_y_en_el_content(world, factory_ports, telegram, client):
    Sim(world, landing=landing_text(diseno={"tema": "editorial"}))
    lead_id = make_panaderia()
    final = armar_landing(client, telegram, lead_id)
    content = written_content(factory_ports)
    assert content["horarios"][1]["horas"] == "[COMPLETAR]"  # el builder no inventa: lo deja marcado

    from apps.factory.models import Deliverable

    row = Deliverable.objects.get(lead_id=lead_id, kind=ServiceKind.LANDING.value)
    contract = row.to_contract()
    assert contract.campos_completar == ["horarios[1].horas"]
    assert r"horarios\[1].horas" in final["text"]  # (Markdown escapado) /armar se lo muestra a Ulises


NODE_SCRIPT = """
import { pathToFileURL } from "node:url";
import fs from "node:fs";
const view = await import(pathToFileURL(process.argv[2]).href);
const content = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
const v = view.buildView(content);
const meta = view.tituloMeta(v);
console.log(JSON.stringify({ view: v, meta }));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="Node no está en la imagen web (corre en el host)")
def test_modo_limpio_ningun_completar_llega_a_la_vista_de_la_plantilla(world, factory_ports, telegram, client, tmp_path):
    Sim(
        world,
        landing=landing_text(
            colores=None,
            diseno={"tema": "editorial"},
            whatsapp="[COMPLETAR]",
            direccion="[COMPLETAR]",
            eslogan="[COMPLETAR]",
            horarios=[{"dias": "Lunes a sábado", "horas": "[COMPLETAR]"}],
        ),
    )
    lead_id = make_panaderia()
    ig(client, lead_id)
    armar_landing(client, telegram, lead_id)
    content = written_content(factory_ports)
    assert "[COMPLETAR]" in json.dumps(content)  # el contenido sí los trae...
    assert_valid(content)

    script = tmp_path / "run_view.mjs"
    script.write_text(NODE_SCRIPT, encoding="utf-8")
    done = subprocess.run(
        ["node", str(script), str(LANDING_DIR / "lib" / "view.mjs"), str(build_dir(factory_ports) / "content.json")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=True,
    )
    out = json.loads(done.stdout)
    assert "[COMPLETAR]" not in done.stdout  # ...pero la vista (campos, título, meta) no
    view = out["view"]
    assert view["wa"] in ("", None) or "wa.me" not in view["wa"]  # sin WhatsApp no hay botón
    assert view["secciones"]["horarios"] is False
    assert view["diseno"]["tema"] == "editorial"
    assert [g["src"] for g in view["galeria"]] == ["/fotos/ig/02.png", "/fotos/ig/00.png"]
    assert "[COMPLETAR]" not in out["meta"]["title"] + out["meta"]["description"]


# --- 6: fotos_utiles saneadas -------------------------------------------------------------


def test_fotos_utiles_fuera_de_rango_o_repetidas_se_sanean(world, factory_ports, telegram, client, settings):
    # 4 imágenes: 9 y -1 fuera de rango, el segundo 1 repetido, "0" string aceptado, true y 2.5 basura.
    Sim(world, fotos_utiles=[9, 1, 1, -1, "0", True, 2.5, 3])
    lead_id = make_panaderia()
    ig(client, lead_id)
    lead = registry.get_lead_repository().get(lead_id)
    assert lead.brand_profile["fotos_utiles"] == [1, 0, 3]
    assert "3 fotos sirven para la landing" in last_sent(telegram)["text"]

    armar_landing(client, telegram, lead_id)
    content = written_content(factory_ports)
    assert [g["src"] for g in content["galeria"]] == ["/fotos/ig/01.jpg", "/fotos/ig/00.png", "/fotos/ig/03.jpg"]
    assert_valid(content)


def test_fotos_utiles_no_lista_queda_vacio_y_el_armado_cae_en_stock(world, factory_ports, telegram, client):
    Sim(world, fotos_utiles="todas")
    lead_id = make_panaderia()
    ig(client, lead_id)
    assert registry.get_lead_repository().get(lead_id).brand_profile["fotos_utiles"] == []
    assert "sirve" not in last_sent(telegram)["text"]

    armar_landing(client, telegram, lead_id)
    assert "galeria" not in written_content(factory_ports)


def test_un_hueco_de_imagen_no_corre_los_indices(world, factory_ports, telegram, client, settings, http_mock):
    """Si el CDN falla en la foto 1, `download_images` la saltea y las demás se numeran 0, 1, 2:
    los índices del modelo (sobre lo enviado) y los archivos guardados siguen coincidiendo."""
    sim = Sim(world, fotos_utiles=[2, 0])
    http_mock.get(f"{CDN}/p1.jpg").mock(return_value=httpx.Response(404))
    lead_id = make_panaderia()
    ig(client, lead_id)
    assert stored_names(settings, lead_id) == ["00.png", "01.png", "02.jpg"]
    assert registry.get_lead_repository().get(lead_id).brand_profile["fotos_utiles"] == [2, 0]
    armar_landing(client, telegram, lead_id)
    content = written_content(factory_ports)
    assert [g["src"] for g in content["galeria"]] == ["/fotos/ig/02.jpg", "/fotos/ig/00.png"]
    assert len(sim.landing_requests) == 1
