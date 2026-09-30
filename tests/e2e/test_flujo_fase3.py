"""3.Q — Integración Fase 3: `/armar landing` de punta a punta.

Telegram (webhook) → confirmación de costo → botón "Sí, armar" → `build_and_report`
(Celery eager) → `TemplateServiceBuilder` → `AnthropicLLMClient.generate_content`
(Messages API real del SDK, mockeada con respx y respuestas grabadas de 3.I1) → validación
contra `schema.json` → copia de la plantilla real → compilación (Node se reemplaza) →
Cloudflare Pages (mockeado entero) → `Deliverable` → mensaje a Ulises con el preview y los
`[COMPLETAR]`.

Implementaciones reales en el registry y `assert_all_mocked=True`: cualquier request sin
ruta falla, y cada test que lo pide verifica que solo se habló con Anthropic, Cloudflare y
Telegram (nada llega al cliente). Los 3 casos con leads de verdad son manuales (ver el
reporte de 3.Q); acá no hay forma de automatizarlos.
"""

from __future__ import annotations

import json
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.factory.builder import purge_old_previews
from apps.factory.models import Deliverable
from apps.leads.models import Interaction as InteractionModel
from apps.leads.models import Lead as LeadModel
from conftest import (
    ALLOWED_HOSTS,
    OWNER,
    AnthropicMessages,
    as_incoming,
    content_fixture,
    ficha_of,
    landing_message_with,
    last_sent,
    make_panaderia,
    owner_callback,
    owner_command,
    post_webhook,
)
from core import costs
from core.contracts import registry
from core.contracts.types import DeliverableStatus, LeadStatus, ServiceKind
from core.costs.models import ApiCost

pytestmark = pytest.mark.django_db


def hosts_called(http_mock) -> set[str]:
    return {call.request.url.host for call in http_mock.calls}


def armar(client, telegram, lead_id: int, kind: str = "landing"):
    """`/armar <kind> #<id>` + clic en "Sí, armar". Devuelve (confirmación, resultado)."""
    assert post_webhook(client, owner_command(f"/armar {kind} #{lead_id}")).status_code == 200
    confirmation = last_sent(telegram)
    rows = confirmation["reply_markup"]["inline_keyboard"]
    ok = next(b for row in rows for b in row if b["callback_data"].startswith("armar:ok:"))
    before = len(telegram.of("sendMessage"))
    resp = post_webhook(client, owner_callback(ok["callback_data"], as_incoming(confirmation)))
    assert resp.status_code == 200
    replies = telegram.of("sendMessage")[before:]
    assert len(replies) == 1  # el aviso final (el "Armando…" es un edit)
    return confirmation, replies[0]


# --- Flujo completo -------------------------------------------------------------


def test_armar_landing_de_punta_a_punta(factory_ports, telegram, anthropic_messages, cloudflare, client, http_mock):
    for port in ("lead_repository", "llm_client", "notifier", "service_builder"):
        assert not registry.is_fake(port)
    assert type(registry.get_service_builder()).__name__ == "TemplateServiceBuilder"
    lead_id = make_panaderia()

    # 1. /armar landing #id: confirmación con costo estimado y botones, sin gastar nada.
    assert post_webhook(client, owner_command(f"/armar landing #{lead_id}")).status_code == 200
    confirmation = last_sent(telegram)
    assert confirmation["chat_id"] == OWNER
    assert "Panadería El Trigal" in confirmation["text"]
    assert "USD 0.05" in confirmation["text"] or "USD 0,05" in confirmation["text"]
    assert "no se manda nada al cliente" in confirmation["text"]
    buttons = [b for row in confirmation["reply_markup"]["inline_keyboard"] for b in row]
    assert [b["callback_data"] for b in buttons] == [f"armar:ok:landing:{lead_id}", "armar:no"]
    assert anthropic_messages.route.call_count == 0 and not ApiCost.objects.exists()
    assert not Deliverable.objects.exists()

    # 2. Clic en "Sí, armar": edita a "Armando…" sin botones y el build corre (eager).
    resp = post_webhook(client, owner_callback(buttons[0]["callback_data"], as_incoming(confirmation)))
    assert resp.status_code == 200
    assert len(telegram.of("answerCallbackQuery")) == 1
    (edit,) = telegram.of("editMessageText")
    assert edit["message_id"] == 700 and "Armando" in edit["text"]
    assert not edit.get("reply_markup", {}).get("inline_keyboard")

    # 3. Anthropic: un solo request a Sonnet con el system cacheado y el contexto real del lead.
    assert anthropic_messages.route.call_count == 1
    (req,) = anthropic_messages.requests
    assert req["model"] == "claude-sonnet-5"
    ctx = ficha_of(req)
    assert ctx["nombre"] == "Panadería El Trigal"
    assert ctx["web_check"]["social_profile"] == "facebook"  # el web_check de 1.D3 llega al prompt
    assert ctx["notas"] == content_fixture("lead_panaderia.json")["notas"]

    # 4. Deliverable: borrador con preview de Cloudflare y los [COMPLETAR] del contenido.
    d = Deliverable.objects.get()
    assert (d.lead_id, d.kind, d.estado) == (lead_id, "landing", DeliverableStatus.BORRADOR.value)
    assert d.error == "" and not d.modelo_economico and d.modelo == "sonnet"
    assert d.preview_url.startswith("https://") and d.preview_url.endswith(f"{d.pages_project}.pages.dev")
    assert d.pages_project == cloudflare.projects[0] and len(cloudflare.projects) == 1
    assert d.pendientes == ["horarios[1].horas"]
    assert d.content["nombre"] == "Panadería El Trigal"

    # 5. Cloudflare: un deployment, con `noindex` (los previews de Pages son públicos).
    assert cloudflare.deploy_route.call_count == 1
    body = cloudflare.deployments[0].content.decode("utf-8", "replace")
    assert "X-Robots-Tag: noindex" in body
    texts = cloudflare.uploaded_texts()
    assert any('name="robots" content="noindex' in t for t in texts)
    assert any("Disallow: /" in t for t in texts)

    # 6. El aviso final a Ulises: link del preview + campos [COMPLETAR] + "no se mandó nada".
    result = last_sent(telegram)
    assert result["chat_id"] == OWNER
    assert "Borrador" in result["text"] and f"borrador #{d.id}" in result["text"]
    assert d.preview_url in result["text"].replace("\\", "")
    assert "horarios\\[1].horas" in result["text"]
    assert "No se mandó nada al cliente" in result["text"]
    assert "modelo económico" not in result["text"]

    # 7. Gasto real: una fila de Anthropic (Sonnet) con el usage grabado, dentro del presupuesto.
    (cost,) = ApiCost.objects.filter(proveedor="anthropic")
    assert cost.metadata["modelo"] == "sonnet" and cost.usd > Decimal("0")
    assert cost.usd == costs.month_total() < Decimal("0.10")  # ~USD 0.05 por landing (3.F4 estima 0.05)

    # 8. Nada salió a otro lado.
    assert hosts_called(http_mock) <= ALLOWED_HOSTS
    assert {"api.anthropic.com", "api.cloudflare.com", "api.telegram.org"} <= hosts_called(http_mock)


# --- Nada se envía al cliente ---------------------------------------------------------


def test_nada_se_envia_al_cliente(factory_ports, telegram, anthropic_messages, cloudflare, client, http_mock):
    """El flujo termina en un link para Ulises: ni mensajes al cliente, ni cambios en el lead."""
    lead_id = make_panaderia()
    lead_before = LeadModel.objects.values().get(pk=lead_id)
    interactions_before = list(InteractionModel.objects.filter(lead_id=lead_id).values_list("id", "kind", "text"))

    armar(client, telegram, lead_id)

    # Telegram: todo va al chat del owner (nunca al teléfono del lead) y no hay más que texto/edits.
    assert {p["chat_id"] for p in telegram.of("sendMessage")} == {OWNER}
    assert {name for name, _ in telegram.calls} <= {"sendMessage", "editMessageText", "answerCallbackQuery"}
    # Solo Anthropic (contenido), Cloudflare (preview) y Telegram: ni WhatsApp, ni Vapi, ni la web del lead.
    assert hosts_called(http_mock) <= ALLOWED_HOSTS
    assert not any("facebook" in str(c.request.url) or "wa.me" in str(c.request.url) for c in http_mock.calls)
    # El lead no se toca: mismo estado, mismos datos, ninguna interacción nueva (ni "enviado").
    assert LeadModel.objects.values().get(pk=lead_id) == lead_before
    assert list(InteractionModel.objects.filter(lead_id=lead_id).values_list("id", "kind", "text")) == interactions_before
    assert registry.get_lead_repository().get(lead_id).status == LeadStatus.NUEVO
    # El Deliverable queda en borrador: pasar a "enviado" es una decisión de Ulises, no del build.
    assert Deliverable.objects.get().estado == DeliverableStatus.BORRADOR.value
    assert Deliverable.objects.count() == 1


def test_el_deliverable_de_landing_va_a_cloudflare_no_al_cliente(
    factory_ports, telegram, anthropic_messages, cloudflare, client
):
    """El único link que existe es el preview de Pages, y es para Ulises (con noindex)."""
    lead_id = make_panaderia()
    _, result = armar(client, telegram, lead_id)
    d = Deliverable.objects.get()
    assert ".pages.dev" in d.preview_url
    assert result["text"].count("https://") >= 1
    assert "wa.me" not in result["text"]


# --- Contenido inventado --------------------------------------------------------------


def test_reseñas_y_precios_inventados_no_llegan_al_borrador(
    factory_ports, telegram, http_mock, cloudflare, client
):
    """Si el modelo inventa reseñas, premios o precios (`landing_inventado.json`), el
    postproceso de 3.I1 los saca antes de que el builder valide y suba nada."""
    anthropic = AnthropicMessages(http_mock, ["landing_inventado.json"])
    lead_id = make_panaderia()
    armar(client, telegram, lead_id)

    d = Deliverable.objects.get()
    assert d.error == "" and d.preview_url
    assert d.content["resenas"] == []
    assert "premios" not in d.content
    assert "María G." not in json.dumps(d.content, ensure_ascii=False)
    assert "premiada" not in d.content["textos"]["sobre_nosotros"].lower()
    precios = {s["titulo"]: s.get("precio") for s in d.content["servicios"]}
    assert precios["Facturas"] == "$4500 la docena"  # está en las notas del lead
    assert precios["Pan del día"] is None and precios["Tortas por encargo"] is None
    assert anthropic.route.call_count == 1
    # Lo que se subió a Cloudflare es el contenido ya limpio (content.json va dentro del build).
    assert "María G." not in " ".join(cloudflare.uploaded_texts())


# --- Fallos: siempre borrador + aviso claro, nunca silencio ---------------------------


def test_contenido_invalido_dos_veces_avisa_sin_preview(factory_ports, telegram, http_mock, cloudflare, client):
    """Schema inválido → un reintento con el error → si vuelve a fallar: borrador con error,
    aviso a Ulises y nada sube a Cloudflare."""
    anthropic = AnthropicMessages(http_mock, [landing_message_with(whatsapp="no tiene")])
    lead_id = make_panaderia()
    _, result = armar(client, telegram, lead_id)

    assert anthropic.route.call_count == 2
    assert "previous" not in json.dumps(anthropic.requests[0])
    assert "no validó contra el schema" in json.dumps(anthropic.requests[1], ensure_ascii=False)
    assert "whatsapp" in json.dumps(anthropic.requests[1], ensure_ascii=False)  # el error nombra el campo
    d = Deliverable.objects.get()
    assert d.estado == DeliverableStatus.BORRADOR.value and d.preview_url == ""
    assert "schema.json" in d.error
    assert "Sin preview" in result["text"]
    assert cloudflare.deploy_route.call_count == 0 and cloudflare.projects == []
    assert result["chat_id"] == OWNER
    assert ApiCost.objects.filter(proveedor="anthropic").count() == 2  # los dos intentos se cobran


def test_cloudflare_caido_deja_borrador_con_error(factory_ports, telegram, anthropic_messages, http_mock, client):
    http_mock.route(host="api.cloudflare.com").respond(
        500, json={"success": False, "errors": [{"code": 1000, "message": "boom"}]}
    )
    lead_id = make_panaderia()
    _, result = armar(client, telegram, lead_id)

    d = Deliverable.objects.get()
    assert d.estado == DeliverableStatus.BORRADOR.value and d.preview_url == ""
    assert "Cloudflare" in d.error and d.build_path
    assert "Sin preview" in result["text"]
    assert hosts_called(http_mock) <= ALLOWED_HOSTS


def test_sin_credenciales_de_cloudflare_deja_el_build_local(
    factory_ports, telegram, anthropic_messages, cloudflare, client
):
    factory_ports.CLOUDFLARE_API_TOKEN = ""
    lead_id = make_panaderia()
    _, result = armar(client, telegram, lead_id)

    d = Deliverable.objects.get()
    assert d.preview_url == "" and "CLOUDFLARE_API_TOKEN" in d.error
    assert cloudflare.projects == [] and cloudflare.deploy_route.call_count == 0
    assert "Sin preview" in result["text"]


# --- Presupuesto ------------------------------------------------------------------------


def test_sonnet_cortado_arma_con_haiku_y_lo_marca(factory_ports, telegram, http_mock, cloudflare, client):
    """Con USD 9 gastados Sonnet se apaga: la confirmación avisa, el build usa Haiku y el
    `Deliverable` queda marcado como "generado con modelo económico"."""
    anthropic = AnthropicMessages(http_mock, ["landing_haiku.json"])
    costs.track("vapi", "gasto previo", "9")
    lead_id = make_panaderia()

    confirmation, result = armar(client, telegram, lead_id)

    assert "modelo económico" in confirmation["text"]
    assert anthropic.requests[0]["model"] == "claude-haiku-4-5"
    d = Deliverable.objects.get()
    assert d.modelo_economico and d.modelo == "haiku" and d.error == "" and d.preview_url
    assert "modelo económico" in result["text"]
    (cost,) = ApiCost.objects.filter(proveedor="anthropic")
    assert cost.metadata["modelo"] == "haiku"
    assert costs.month_total() < Decimal("10")


def test_sin_presupuesto_ni_para_haiku_no_hay_boton_ni_gasto(factory_ports, telegram, http_mock, client):
    anthropic = AnthropicMessages(http_mock, ["landing_sonnet.json"])
    costs.track("vapi", "gasto previo", "9.99")
    lead_id = make_panaderia()

    assert post_webhook(client, owner_command(f"/armar landing #{lead_id}")).status_code == 200
    sent = last_sent(telegram)
    assert "No hay presupuesto" in sent["text"]
    assert not sent.get("reply_markup")
    assert anthropic.route.call_count == 0 and not Deliverable.objects.exists()

    # Aun forzando el callback, el builder respeta el techo y avisa (no gasta ni sube nada).
    d_before = ApiCost.objects.count()
    resp = post_webhook(client, owner_callback(f"armar:ok:landing:{lead_id}", as_incoming(sent)))
    assert resp.status_code == 200
    assert "presupuesto" in last_sent(telegram)["text"].lower()
    assert anthropic.route.call_count == 0 and ApiCost.objects.count() == d_before
    assert not Deliverable.objects.exists()


# --- Otros servicios y bordes -------------------------------------------------------------


def test_armar_bot_no_sube_sitio_y_deja_el_json(factory_ports, telegram, http_mock, cloudflare, client):
    anthropic = AnthropicMessages(http_mock, ["bot_whatsapp_sonnet.json"])
    lead_id = make_panaderia()
    _, result = armar(client, telegram, lead_id, kind="bot")

    d = Deliverable.objects.get()
    assert d.kind == ServiceKind.BOT_WHATSAPP.value and d.estado == DeliverableStatus.BORRADOR.value
    assert d.preview_url == "" and d.error == "" and d.build_path.endswith("flow.json")
    assert cloudflare.projects == [] and cloudflare.deploy_route.call_count == 0
    assert anthropic.route.call_count == 1
    assert "El JSON quedó en el servidor" in result["text"]
    assert "No se mandó nada al cliente" in result["text"]


def test_cancelar_no_gasta_nada(factory_ports, telegram, anthropic_messages, cloudflare, client):
    lead_id = make_panaderia()
    assert post_webhook(client, owner_command(f"/armar landing #{lead_id}")).status_code == 200
    confirmation = last_sent(telegram)
    assert post_webhook(client, owner_callback("armar:no", as_incoming(confirmation))).status_code == 200
    assert "cancelado" in telegram.of("editMessageText")[-1]["text"].lower()
    assert anthropic_messages.route.call_count == 0 and cloudflare.deploy_route.call_count == 0
    assert not Deliverable.objects.exists() and not ApiCost.objects.exists()


def test_doble_clic_no_arma_dos_veces(factory_ports, telegram, anthropic_messages, cloudflare, client):
    lead_id = make_panaderia()
    assert post_webhook(client, owner_command(f"/armar landing #{lead_id}")).status_code == 200
    confirmation = last_sent(telegram)
    update = owner_callback(f"armar:ok:landing:{lead_id}", as_incoming(confirmation))
    assert post_webhook(client, update).status_code == 200
    assert post_webhook(client, update).status_code == 200
    assert Deliverable.objects.count() == 1 and anthropic_messages.route.call_count == 1


def test_solo_el_owner_puede_armar(factory_ports, telegram, anthropic_messages, cloudflare, client):
    lead_id = make_panaderia()
    intruso = 999999
    message = {"message_id": 1, "date": 0, "text": "confirmación"}
    for update in (
        owner_command(f"/armar landing #{lead_id}", chat_id=intruso),
        owner_callback(f"armar:ok:landing:{lead_id}", message, chat_id=intruso),
    ):
        assert post_webhook(client, update).status_code == 200
    assert telegram.any.call_count == 0
    assert anthropic_messages.route.call_count == 0 and not Deliverable.objects.exists()


def test_lead_inexistente_avisa_y_no_gasta(factory_ports, telegram, anthropic_messages, cloudflare, client):
    assert post_webhook(client, owner_command("/armar landing #9999")).status_code == 200
    assert "No existe el lead #9999" in last_sent(telegram)["text"]
    assert anthropic_messages.route.call_count == 0 and not Deliverable.objects.exists()


# --- Limpieza de previews ----------------------------------------------------------------------


def test_preview_a_los_60_dias_se_borra_de_cloudflare(
    factory_ports, telegram, anthropic_messages, cloudflare, client
):
    lead_id = make_panaderia()
    armar(client, telegram, lead_id)
    d = Deliverable.objects.get()
    assert d.preview_url

    # Antes de los 60 días no se toca.
    assert purge_old_previews(now=timezone.now() + timedelta(days=59)) == 0
    assert cloudflare.deleted == []
    # A los 61 se borra el proyecto y el Deliverable pierde el link (el borrador sigue).
    assert purge_old_previews(now=timezone.now() + timedelta(days=61)) == 1
    assert cloudflare.deleted == [d.pages_project]
    d.refresh_from_db()
    assert d.preview_url == "" and d.preview_borrado_at is not None
    assert d.estado == DeliverableStatus.BORRADOR.value
