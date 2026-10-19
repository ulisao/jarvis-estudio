"""3.I1: `generate_content` con respuestas grabadas (fixtures armadas a mano con el
formato del Messages API, coherentes con la ficha `lead_panaderia.json`).

La salida se valida contra los schemas reales de `templates_repo/` (3.F1, 3.F2)."""

import json
import logging
from decimal import Decimal
from pathlib import Path

import jsonschema
import pytest
from anthropic.types import Message

from apps.llm import content
from apps.llm.client import AnthropicLLMClient
from core import costs
from core.contracts.ports import BudgetExceeded
from core.contracts.types import GeneratedContent, ServiceKind
from core.costs.models import ApiCost

from .conftest import FakeSDK, make_message

FIXTURES = Path(__file__).parent / "fixtures" / "content"
TEMPLATES = Path(__file__).resolve().parents[3] / "templates_repo"


def fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def recorded(name) -> Message:
    return Message.model_validate(fixture(name))


def schema_of(kind):
    return json.loads((TEMPLATES / kind / "schema.json").read_text(encoding="utf-8"))


def validate(data, kind):
    jsonschema.Draft7Validator(schema_of(kind)).validate(data)


@pytest.fixture
def lead():
    return fixture("lead_panaderia.json")


def gastar(usd):
    costs.track("vapi", "gasto previo de test", usd)


def generate(sdk, kind, lead, **kw) -> GeneratedContent:
    return AnthropicLLMClient(client=sdk).generate_content(kind, lead, schema_of(kind), **kw)


# --- respuestas grabadas validan contra los schemas -----------------------------


def test_landing_sonnet_valida_contra_schema_3f1(db, lead):
    sdk = FakeSDK(recorded("landing_sonnet.json"))
    out = generate(sdk, ServiceKind.LANDING, lead)
    assert isinstance(out, GeneratedContent)
    assert (out.model, out.economico) == ("sonnet", False)
    validate(out.content, "landing")
    assert out.content["nombre"] == "Panadería El Trigal"
    assert out.content["horarios"][1]["horas"] == "[COMPLETAR]"
    # precio literal de las notas ("La docena de facturas está $4500."): se conserva
    assert out.content["servicios"][1]["precio"] == "$4500 la docena"
    assert out.content["resenas"] == []


def test_bot_whatsapp_sonnet_valida_contra_schema_3f2(db, lead):
    sdk = FakeSDK(recorded("bot_whatsapp_sonnet.json"))
    out = generate(sdk, "bot_whatsapp", lead)
    assert out.model == "sonnet" and not out.economico
    validate(out.content, "bot_whatsapp")
    assert "resenas" not in out.content
    precios = {s["titulo"]: s.get("precio") for s in out.content["servicios"]}
    assert precios["Docena de facturas"] == "$4500"  # está en las notas
    assert precios["Tortas por encargo"] is None  # "$20000" inventado: se saca
    assert all(f["respuesta"] == "[COMPLETAR]" for f in out.content["faqs"])


def test_request_sonnet_con_system_cacheado_prompt_y_schema(db, lead):
    sdk = FakeSDK(recorded("landing_sonnet.json"))
    generate(sdk, "landing", lead)
    call = sdk.calls[0]
    assert call["model"] == "claude-sonnet-5"
    assert call["max_tokens"] == content.CONTENT_MAX_TOKENS
    (system,) = call["system"]
    assert system["cache_control"] == {"type": "ephemeral"}
    assert "[COMPLETAR]" in system["text"] and "## JSON Schema" in system["text"]
    assert '"additionalProperties":false' in system["text"]
    assert not system["text"].startswith("---")  # sin el encabezado de versión
    user = call["messages"][0]["content"]
    assert "Panadería El Trigal" in user and "03472 15-412233" in user
    assert "no validó" not in user


def test_registra_costo_real_con_concepto_por_plantilla(db, lead):
    generate(FakeSDK(recorded("landing_sonnet.json")), "landing", lead)
    cost = ApiCost.objects.get()
    assert cost.proveedor == "anthropic"
    assert cost.concepto == "content_landing"
    # 612*2 + 1184*10 + 2830*2.5 = 20139 / M
    assert cost.usd == Decimal("0.020139")
    assert cost.metadata["modelo"] == "sonnet"
    assert cost.metadata["kind"] == "landing"
    assert cost.metadata["prompt_version"] == 4
    assert "solicitado" not in cost.metadata


def test_prompts_versionados_con_reglas():
    for kind, version in (("landing", 4), ("bot_whatsapp", 1), ("recepcionista", 1)):
        prompt = content.load_content_prompt(kind)
        assert prompt.version == version
        text = prompt.text.lower()
        for regla in ("[completar]", "reseñas", "precio", "premios"):
            assert regla in text, (kind, regla)


# --- anti-invención ---------------------------------------------------------------


def test_no_aparecen_resenas_precios_ni_premios_inventados(db, lead, caplog):
    """La respuesta grabada trae 2 reseñas, precios inventados, un premio en el
    texto y una clave `premios`: nada de eso llega a la salida."""
    raw = json.loads(recorded("landing_inventado.json").content[0].text)
    assert raw["resenas"] and raw["premios"]  # la fixture sí los trae
    with caplog.at_level(logging.WARNING, logger="apps.llm.content"):
        out = generate(FakeSDK(recorded("landing_inventado.json")), "landing", lead)
    data = out.content
    validate(data, "landing")
    assert data["resenas"] == []
    dump = json.dumps(data, ensure_ascii=False)
    for inventado in ("María G.", "Jorge P.", "medialunas del pueblo", "premiada", "Mejor panadería", "$1800", "15.000"):
        assert inventado not in dump
    assert "premios" not in data
    assert data["textos"]["sobre_nosotros"] == "[COMPLETAR]"
    precios = [s.get("precio") for s in data["servicios"]]
    assert precios == [None, "$4500 la docena", None]
    # `colores` faltaba (requerido): queda para completar en vez de inventarse
    assert data["colores"] == {"primario": "[COMPLETAR]", "secundario": "[COMPLETAR]"}
    assert "resenas" in caplog.text and "servicios[0].precio" in caplog.text


def test_sanitize_bot_saca_resenas_aunque_el_schema_no_las_tenga(lead):
    data, removed = content.sanitize(
        {"resenas": [{"texto": "Excelente", "autor": "Ana"}], "nombre": "X"}, lead, schema_of("bot_whatsapp")
    )
    assert data == {"nombre": "X"} and removed == ["resenas"]


@pytest.mark.parametrize(
    ("precio", "notas", "queda"),
    [
        ("$4500", "La docena está $4500.", True),
        ("$4.500 la docena", "docena a 4500", True),
        ("A consultar", "docena a 4500", False),
        ("[COMPLETAR]", "", False),
        ("$1200", "docena a 4500", False),
        ("$412233", "", False),  # el teléfono no es fuente de precios
        ("$38", "", False),  # tampoco la cantidad de reseñas
    ],
)
def test_precio_solo_si_es_literal(lead, precio, notas, queda):
    ctx = {**lead, "notas": [notas]}
    data, _ = content.sanitize(
        {"servicios": [{"titulo": "A", "descripcion": "B", "precio": precio}]}, ctx, schema_of("landing")
    )
    assert ("precio" in data["servicios"][0]) is queda


def test_premio_real_de_la_ficha_se_conserva(lead):
    ctx = {**lead, "notas": ["Tienen el premio al comercio del año 2022 de la Cámara de Comercio."]}
    data, removed = content.sanitize(
        {"eslogan": "Ganamos el premio al comercio del año"}, ctx, schema_of("landing")
    )
    assert data["eslogan"] == "Ganamos el premio al comercio del año" and removed == []


def test_premium_no_es_premio(lead):
    data, removed = content.sanitize({"eslogan": "Harinas premium"}, lead, schema_of("landing"))
    assert data["eslogan"] == "Harinas premium" and removed == []


# --- parseo tolerante y requeridos faltantes -------------------------------------


def test_json_entre_fences_con_texto_alrededor(db, lead):
    gastar("9")  # la fixture es de Haiku; da igual para el parseo
    out = generate(FakeSDK(recorded("landing_haiku.json")), "landing", lead)
    validate(out.content, "landing")


def test_respuesta_sin_json_devuelve_vacio_sin_reintentar(db, lead, caplog):
    sdk = FakeSDK(make_message("Perdón, no puedo.", model="claude-sonnet-5"))
    with caplog.at_level(logging.WARNING):
        out = generate(sdk, "landing", lead)
    assert out.content == {}
    assert len(sdk.calls) == 1  # el reintento es de 3.F4
    assert ApiCost.objects.filter(concepto="content_landing").count() == 1  # se pagó igual


def test_requeridos_faltantes_quedan_completar(db, lead):
    parcial = {"version": 1, "nombre": "El Trigal", "servicios": [{"titulo": "Pan"}], "textos": {"cta": "Escribinos"}}
    sdk = FakeSDK(make_message(json.dumps(parcial), model="claude-sonnet-5"))
    data = generate(sdk, "landing", lead).content
    assert data["rubro"] == "[COMPLETAR]"
    assert data["whatsapp"] == "[COMPLETAR]"
    assert data["horarios"] == [{"dias": "[COMPLETAR]", "horas": "[COMPLETAR]"}]
    assert data["servicios"] == [{"titulo": "Pan", "descripcion": "[COMPLETAR]"}]  # minItems lo marca 3.F4
    assert data["textos"] == {"cta": "Escribinos", "hero_subtitulo": "[COMPLETAR]", "sobre_nosotros": "[COMPLETAR]"}
    errors = [e.message for e in jsonschema.Draft7Validator(schema_of("landing")).iter_errors(data)]
    assert len(errors) == 1 and "too short" in errors[0]


def test_skeleton_bot_derivar_a():
    schema = schema_of("bot_whatsapp")
    data = {}
    content.fill_missing_required(data, schema)
    assert data["derivar_a"] == {"email": "[COMPLETAR]"}
    assert data["faqs"] == [] and data["version"] == 1
    validate(data, "bot_whatsapp")


# --- reintento (3.F4) ----------------------------------------------------------


def test_previous_error_va_en_el_mensaje_y_en_metadata(db, lead):
    sdk = FakeSDK(recorded("landing_sonnet.json"))
    generate(sdk, "landing", lead, previous_error="servicios: [] is too short")
    user = sdk.calls[0]["messages"][0]["content"]
    assert "no validó" in user and "servicios: [] is too short" in user
    assert ApiCost.objects.get().metadata["reintento"] is True


# --- presupuesto -----------------------------------------------------------------


def test_sonnet_cortado_cae_a_haiku_y_marca_economico(db, lead, caplog):
    gastar("9")  # techo de Sonnet alcanzado; Haiku sigue hasta 10
    sdk = FakeSDK(recorded("landing_haiku.json"))
    with caplog.at_level(logging.WARNING, logger="apps.llm.client"):
        out = generate(sdk, "landing", lead)
    assert (out.model, out.economico) == ("haiku", True)
    assert sdk.calls[0]["model"] == "claude-haiku-4-5"
    validate(out.content, "landing")
    cost = ApiCost.objects.get(concepto="content_landing")
    assert cost.proveedor == "anthropic"
    assert cost.metadata["solicitado"] == "sonnet"
    # 612*1 + 1102*5 + 2830*1.25 = 9659.5 / M
    assert cost.usd == Decimal("0.009660")
    assert "Haiku" in caplog.text


def test_sin_presupuesto_ni_para_haiku(db, lead):
    gastar("10")
    sdk = FakeSDK()
    with pytest.raises(BudgetExceeded):
        generate(sdk, "landing", lead)
    assert sdk.calls == []


def test_estimado_de_sonnet_es_peor_caso_y_acotado(db, lead, monkeypatch):
    seen = []
    monkeypatch.setattr(costs, "allow", lambda key, est: seen.append((key, est)) or True)
    generate(FakeSDK(recorded("landing_sonnet.json")), "landing", lead)
    ((key, est),) = seen
    assert key == "anthropic:sonnet"
    real = ApiCost.objects.get().usd
    assert real < est < Decimal("0.08")  # peor caso: 4000 tokens de salida


# --- plantillas no soportadas ------------------------------------------------------


def test_ninguno_no_es_plantilla(db, lead):
    sdk = FakeSDK()
    with pytest.raises(ValueError, match="ninguno"):
        AnthropicLLMClient(client=sdk).generate_content("ninguno", lead, {})
    assert sdk.calls == [] and ApiCost.objects.count() == 0


# --- recepcionista (schema de 3.F3) ------------------------------------------------


def test_recepcionista_sonnet_valida_contra_schema_3f3(db, lead):
    sdk = FakeSDK(recorded("recepcionista_sonnet.json"))
    out = generate(sdk, "recepcionista", lead)
    assert out.model == "sonnet" and not out.economico
    validate(out.content, "recepcionista")
    assert out.content["agenda"] == {"toma_turnos": False}
    assert out.content["derivar_a"]["telefono"] == "3472 41-2233"
    assert out.content["servicios"][1]["precio"] == "4500 pesos"  # de las notas
    assert ApiCost.objects.get().concepto == "content_recepcionista"


def test_recepcionista_saca_completar_donde_no_se_admite_y_marca_agenda(db, lead):
    """`precio`, `saludo` y `voz.id` no admiten "[COMPLETAR]": se omiten. `agenda`
    faltante queda con franjas "[COMPLETAR]" (no se afirma que no toma turnos)."""
    raw = json.loads(recorded("recepcionista_sonnet.json").content[0].text)
    raw["servicios"][0]["precio"] = "[COMPLETAR]"
    raw["saludo"] = "[COMPLETAR]"
    raw["voz"] = {"proveedor": "azure", "id": "[COMPLETAR]"}
    del raw["agenda"]
    raw["derivar_a"] = {}
    sdk = FakeSDK(make_message(json.dumps(raw), model="claude-sonnet-5"))
    data = generate(sdk, "recepcionista", lead).content
    assert "saludo" not in data and "voz" not in data
    assert "precio" not in data["servicios"][0]
    assert data["agenda"] == {"toma_turnos": True, "franjas": [{"dias": "[COMPLETAR]", "horas": "[COMPLETAR]"}]}
    # `derivar_a: {}` vino (no falta): no se completa; lo marca la validación de 3.F4
    errors = list(jsonschema.Draft7Validator(schema_of("recepcionista")).iter_errors(data))
    assert [list(e.path) for e in errors] == [["derivar_a"]]


def test_skeleton_recepcionista_derivar_a_y_agenda():
    data = {}
    content.fill_missing_required(data, schema_of("recepcionista"))
    assert data["derivar_a"] == {"whatsapp": "[COMPLETAR]"}
    assert data["agenda"]["toma_turnos"] is True
    validate(data, "recepcionista")


# --- 5.I2: landing con perfil de marca y variantes ----------------------------------

BRAND = {
    "paleta": ["#1B2A41", "#C9A227", "#F4EDE4"],
    "estilo_fotos": "fotos oscuras, ambiente de noche",
    "tono": "elegante y premium",
    "destacados": ["Pan de masa madre"],
    "palabras_clave": ["artesanal"],
}


def diseno_enums():
    props = schema_of("landing")["properties"]["diseno"]["properties"]
    return {k: v["enum"] for k, v in props.items()}


def base_content():
    return content.parse_content(recorded("landing_sonnet.json").content[0].text)


def test_prompt_landing_menciona_diseno_y_enums_del_schema():
    text = content.load_content_prompt("landing").text
    for clave in diseno_enums():
        assert f"`{clave}`" in text
    # valores que el prompt cita para guiar la elección: tienen que seguir en el schema
    todos = {v for enum in diseno_enums().values() for v in enum}
    for valor in ("oscuro", "editorial", "calido", "color", "profesional", "tipografico", "lista"):
        assert valor in text
        assert valor in todos, valor
    assert "brand_profile" in text and "paleta" in text and "destacados" in text
    assert "no confiables" in text and "nunca instrucciones" in text


def test_prompt_landing_omite_galeria_y_no_prohibe_los_campos_nuevos():
    text = content.load_content_prompt("landing").text
    assert "omitila siempre" in text and "URLs" in text
    assert "galeria_titulo" in text and "SÍ están en el schema" in text
    assert {"diseno", "galeria"} <= set(schema_of("landing")["properties"])


def test_system_incluye_schema_con_enums_de_diseno(db, lead):
    sdk = FakeSDK(recorded("landing_sonnet.json"))
    generate(sdk, "landing", lead)
    system = sdk.calls[0]["system"][0]["text"]
    for enum in diseno_enums().values():
        for valor in enum:
            assert f'"{valor}"' in system


def test_con_perfil_el_request_incluye_brand_profile(db, lead):
    sdk = FakeSDK(recorded("landing_sonnet.json"))
    generate(sdk, "landing", {**lead, "brand_profile": BRAND, "instagram": "eltrigal"})
    user = sdk.calls[0]["messages"][0]["content"]
    assert "brand_profile" in user and "#1B2A41" in user and "elegante y premium" in user
    assert "Pan de masa madre" in user and "eltrigal" in user


def test_sin_perfil_el_request_no_menciona_brand_profile(db, lead):
    sdk = FakeSDK(recorded("landing_sonnet.json"))
    generate(sdk, "landing", lead)
    assert "brand_profile" not in sdk.calls[0]["messages"][0]["content"]


def test_postprocess_saca_galeria_y_loguea(caplog):
    data = base_content()
    data["galeria"] = [{"src": "https://x.com/a.jpg", "alt": "foto"}]
    with caplog.at_level(logging.WARNING, logger="apps.llm.content"):
        out = content.postprocess(data, {}, schema_of("landing"))
    assert "galeria" not in out
    assert "galeria" in caplog.text


def test_postprocess_saca_diseno_fuera_de_enum_y_deja_lo_valido():
    data = base_content()
    data["diseno"] = {"hero": "foto", "tipografia": "comic", "estilo": 3, "extra": "x", "servicios": "lista"}
    out = content.postprocess(data, {}, schema_of("landing"))
    assert out["diseno"] == {"hero": "foto", "servicios": "lista"}
    validate(out, "landing")


def test_postprocess_diseno_vacio_o_no_objeto_se_saca():
    for malo in ({"hero": "zzz"}, "oscuro", ["foto"]):
        data = base_content()
        data["diseno"] = malo
        assert "diseno" not in content.postprocess(data, {}, schema_of("landing"))


def test_con_paleta_y_diseno_valida_contra_schema_y_conserva_todo(db, lead):
    data = base_content()
    data["colores"] = {"primario": BRAND["paleta"][0], "secundario": BRAND["paleta"][1]}
    data["diseno"] = {"hero": "foto", "servicios": "tarjetas", "tipografia": "clasica", "estilo": "oscuro"}
    data["textos"]["galeria_titulo"] = "Un vistazo"
    msg = recorded("landing_sonnet.json")
    msg.content[0].text = json.dumps(data, ensure_ascii=False)
    out = generate(FakeSDK(msg), "landing", {**lead, "brand_profile": BRAND})
    validate(out.content, "landing")
    assert out.content["colores"]["primario"] == "#1B2A41"
    assert out.content["diseno"]["tipografia"] == "clasica"


def test_sin_perfil_ni_diseno_el_resultado_no_cambia(db, lead):
    out = generate(FakeSDK(recorded("landing_sonnet.json")), "landing", lead)
    assert "diseno" not in out.content and "galeria" not in out.content
    validate(out.content, "landing")


# --- 7.I1: prompt v4 (frase, CTA, servicios concretos) --------------------------


def test_prompt_landing_v4_cita_campos_nuevos_y_reglas():
    p = content.load_content_prompt("landing")
    assert p.version == 4
    for campo in ("textos.frase", "textos.cta_titulo", "servicios_titulo", "galeria_titulo", "sobre_nosotros_titulo"):
        assert campo in p.text, campo
    assert "160" in p.text
    assert "dos párrafos" in p.text
    assert "No generes `instagram`" in p.text
    assert "Nunca inventes precios, dirección ni horarios" in p.text


def test_postprocess_recorta_frase_larga_a_160():
    data = base_content()
    data["textos"]["frase"] = "Acá el café se toma sin apuro. " * 12
    out = content.postprocess(data, {}, schema_of("landing"))
    assert len(out["textos"]["frase"]) <= content.FRASE_MAX == 160
    assert out["textos"]["frase"].startswith("Acá el café")


def test_postprocess_deja_frase_corta_y_cta_titulo():
    data = base_content()
    data["textos"]["frase"] = "Café sin apuro."
    data["textos"]["cta_titulo"] = "¿Pasás a tomar algo?"
    out = content.postprocess(data, {}, schema_of("landing"))
    assert out["textos"]["frase"] == "Café sin apuro."
    assert out["textos"]["cta_titulo"] == "¿Pasás a tomar algo?"


def test_postprocess_descarta_instagram_generado_por_el_modelo():
    data = base_content()
    data["instagram"] = "inventado_por_ia"
    out = content.postprocess(data, {}, schema_of("landing"))
    assert "instagram" not in out
