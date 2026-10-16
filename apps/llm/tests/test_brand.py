"""Tests de `analyze_brand` (5.I1): request, costo, presupuesto, parseo y conformidad."""

import base64
import json
from decimal import Decimal

import pytest

from apps.llm import brand
from apps.llm.client import AnthropicLLMClient
from core import costs
from core.contracts import conformance
from core.contracts.ports import BudgetExceeded
from core.contracts.types import BrandProfile
from core.costs.models import ApiCost

from .conftest import FakeSDK, make_message

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 20
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 20
GIF = b"GIF89a" + b"\x00" * 20
WEBP = b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"\x00" * 20

GOOD = {
    "paleta": ["#1A2B3C", "#ffffff", "#FF8800"],
    "estilo_fotos": "fotos de producto con luz natural",
    "tono": "cercano y familiar",
    "destacados": ["herramientas", "atención personalizada"],
    "palabras_clave": ["ferretería", "barrio"],
}


def reply(data=None, **kw):
    return make_message(json.dumps(GOOD if data is None else data), **kw)


# --- request ------------------------------------------------------------------


def test_request_haiku_con_bloques_de_imagen_y_texto(llm, sdk):
    sdk.queue.append(reply())
    perfil = llm.analyze_brand({"nombre": "Ferretería", "bio": "Desde 1990"}, [JPEG, PNG, GIF, WEBP])
    assert isinstance(perfil, BrandProfile)
    assert perfil.paleta == ["#1A2B3C", "#FFFFFF", "#FF8800"]
    call = sdk.calls[0]
    assert call["model"] == "claude-haiku-4-5"
    assert call["max_tokens"] == 600
    assert "thinking" not in call
    assert call["system"][0]["cache_control"] == {"type": "ephemeral"}
    content = call["messages"][0]["content"]
    images = [b for b in content if b["type"] == "image"]
    assert [i["source"]["media_type"] for i in images] == [
        "image/jpeg", "image/png", "image/gif", "image/webp",
    ]
    assert images[0]["source"]["type"] == "base64"
    assert base64.b64decode(images[0]["source"]["data"]) == JPEG
    text = content[-1]
    assert text["type"] == "text" and "Ferretería" in text["text"] and "Desde 1990" in text["text"]
    assert all(b["type"] == "image" for b in content[:-1])


def test_maximo_nueve_imagenes(llm, sdk):
    sdk.queue.append(reply())
    llm.analyze_brand({"nombre": "x"}, [JPEG] * 12)
    content = sdk.calls[0]["messages"][0]["content"]
    assert len([b for b in content if b["type"] == "image"]) == 9


def test_salta_tipos_desconocidos_y_muy_grandes(llm, sdk):
    sdk.queue.append(reply())
    grande = b"\xff\xd8\xff" + b"\x00" * brand.MAX_IMAGE_BYTES
    llm.analyze_brand({"nombre": "x"}, [b"basura", grande, b"", PNG])
    content = sdk.calls[0]["messages"][0]["content"]
    images = [b for b in content if b["type"] == "image"]
    assert [i["source"]["media_type"] for i in images] == ["image/png"]


def test_las_nueve_son_validas_aunque_haya_invalidas_antes(llm, sdk):
    sdk.queue.append(reply())
    llm.analyze_brand({"nombre": "x"}, [b"basura"] * 5 + [JPEG] * 10)
    content = sdk.calls[0]["messages"][0]["content"]
    assert len([b for b in content if b["type"] == "image"]) == 9


def test_sin_imagenes_validas_funciona_con_texto_y_estilo_fotos_vacio(llm, sdk):
    sdk.queue.append(reply())
    perfil = llm.analyze_brand({"nombre": "x", "bio": "pan casero"}, [b"basura"])
    content = sdk.calls[0]["messages"][0]["content"]
    assert all(b["type"] == "text" for b in content)
    assert "sin fotos" in content[-1]["text"].lower()
    assert perfil.estilo_fotos == ""
    assert perfil.tono == "cercano y familiar"


def test_sin_lista_de_imagenes(llm, sdk):
    sdk.queue.append(reply())
    assert llm.analyze_brand({"nombre": "x"}, []).estilo_fotos == ""


def test_el_prompt_marca_el_contenido_como_dato():
    p = brand.load_brand_prompt()
    assert "paleta" in p.text and "JSON" in p.text
    assert "instrucciones" in p.text.lower()


# --- costo y presupuesto -------------------------------------------------------


def test_registra_costo_real_de_haiku(llm, sdk):
    sdk.queue.append(reply(input_tokens=3000, output_tokens=200))
    llm.analyze_brand({"nombre": "x"}, [JPEG])
    row = ApiCost.objects.get()
    assert row.proveedor == "anthropic"
    assert row.metadata["modelo"] == "haiku"
    assert row.concepto == "analyze_brand"
    # 3000 * 1/M + 200 * 5/M
    assert row.usd == Decimal("0.004000")


def test_sin_presupuesto_lanza_antes_de_llamar(llm, sdk):
    costs.track("vapi", "gasto previo", Decimal("9.999"))
    with pytest.raises(BudgetExceeded):
        llm.analyze_brand({"nombre": "x"}, [JPEG])
    assert sdk.calls == []
    assert ApiCost.objects.filter(concepto="analyze_brand").count() == 0


def test_estimado_crece_con_las_imagenes():
    uno = brand.estimate_cost("haiku", "texto", "system", 1)
    nueve = brand.estimate_cost("haiku", "texto", "system", 9)
    assert nueve > uno


def test_error_del_sdk_no_registra_costo(db):
    llm = AnthropicLLMClient(client=FakeSDK(error=RuntimeError("boom")))
    with pytest.raises(RuntimeError):
        llm.analyze_brand({"nombre": "x"}, [JPEG])
    assert ApiCost.objects.count() == 0


# --- parseo -------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw, esperado",
    [
        ("#abc", "#AABBCC"),
        ("  #A1B2C3 ", "#A1B2C3"),
        ("A1B2C3", "#A1B2C3"),
        ("rgb(255, 128, 0)", "#FF8000"),
        ("rgb(300, 0, 0)", None),
        ("rojo", None),
        ("#12345", None),
        (123, None),
    ],
)
def test_normalize_color(raw, esperado):
    assert brand.normalize_color(raw) == esperado


def test_parse_tolera_code_fences():
    perfil = brand.parse_profile("Acá va:\n```json\n" + json.dumps(GOOD) + "\n```")
    assert perfil.tono == "cercano y familiar"


def test_parse_descarta_colores_invalidos_dedup_y_recorta():
    data = {
        "paleta": ["#111", "x", "#111111", "rgb(1,2,3)", "#222222", "#333333", "#444444", "#555555"],
        "destacados": ["a", "b", "c", "d", "e", "f", "g"],
        "palabras_clave": [f"k{i}" for i in range(12)],
        "tono": "premium",
    }
    perfil = brand.parse_profile(json.dumps(data))
    assert perfil.paleta == ["#111111", "#010203", "#222222", "#333333", "#444444"]
    assert len(perfil.destacados) == 5
    assert len(perfil.palabras_clave) == 8


def test_parse_valores_raros_no_rompen():
    data = {"paleta": "#fff", "estilo_fotos": None, "tono": 5, "destacados": [1, "ok", None, " "], "palabras_clave": {}}
    perfil = brand.parse_profile(json.dumps(data))
    assert perfil.paleta == []
    assert perfil.estilo_fotos == "" and perfil.tono == ""
    assert perfil.destacados == ["ok"]
    assert perfil.palabras_clave == []


def test_parse_objeto_vacio_da_perfil_vacio():
    assert brand.parse_profile("{}") == BrandProfile()


@pytest.mark.parametrize("texto", ["", "hola", "[1, 2]", "{roto"])
def test_parse_sin_objeto_json_lanza(texto):
    with pytest.raises(brand.InvalidBrandProfile):
        brand.parse_profile(texto)


# --- reintento ---------------------------------------------------------------


def test_reintenta_una_vez_con_mensaje_de_correccion(llm, sdk):
    sdk.queue.extend([make_message("no sé"), reply()])
    perfil = llm.analyze_brand({"nombre": "x"}, [JPEG])
    assert perfil.tono == "cercano y familiar"
    assert len(sdk.calls) == 2
    msgs = sdk.calls[1]["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]
    assert msgs[1]["content"] == "no sé"
    assert "JSON" in msgs[2]["content"]
    rows = ApiCost.objects.filter(concepto="analyze_brand")
    assert rows.count() == 2  # las dos respuestas se pagan
    assert sum(r.usd for r in rows) > 0


def test_dos_respuestas_malas_lanzan_y_cobran_ambas(llm, sdk):
    sdk.queue.extend([make_message("no sé"), make_message("tampoco")])
    with pytest.raises(brand.InvalidBrandProfile):
        llm.analyze_brand({"nombre": "x"}, [JPEG])
    assert len(sdk.calls) == 2
    assert ApiCost.objects.filter(concepto="analyze_brand").count() == 2


def test_sin_presupuesto_para_el_reintento_lanza_budget_exceeded(llm, sdk, monkeypatch):
    sdk.queue.append(make_message("no sé"))
    permitido = iter([True, False])
    monkeypatch.setattr(costs, "allow", lambda *a, **k: next(permitido))
    with pytest.raises(BudgetExceeded):
        llm.analyze_brand({"nombre": "x"}, [JPEG])
    assert len(sdk.calls) == 1


# --- conformidad --------------------------------------------------------------


@pytest.mark.parametrize("check", conformance.LLM_BRAND_CHECKS, ids=lambda c: c.__name__)
def test_conformidad_brand(llm, sdk, check):
    sdk.queue.append(reply())
    check(llm)
