"""generate_landing_html (8.I1): bloques, system cacheado, extracción, reintento, costos."""

from __future__ import annotations

import base64
import io
import json
import logging

import pytest

from apps.llm import landing
from core import costs
from core.contracts.ports import BudgetExceeded
from core.contracts.types import GeneratedHtml
from core.costs.models import ApiCost

from .conftest import FakeSDK, make_message

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 32

LANDING_OK = (
    '<!doctype html><html lang="es"><head><meta charset="utf-8"><title>Ferretería</title>'
    '<meta name="robots" content="noindex"></head><body>'
    '<img src="fotos/ig/01.jpg" alt="a"><img src="fotos/ig/02.jpg" alt="b"></body></html>'
)

LEAD = {"nombre": "Ferretería Don Pepe", "rubro": "ferretería", "brand_profile": {"tono": "cercano"}}
FOTOS = [("fotos/ig/01.jpg", JPG), ("fotos/ig/02.jpg", PNG)]


def sonnet(text: str = LANDING_OK, **kw):
    return make_message(text, model="claude-sonnet-5", **kw)


def call(llm, **kw):
    fotos = kw.pop("fotos", FOTOS)
    referencias = kw.pop("referencias", [PNG])
    return llm.generate_landing_html(LEAD, fotos, referencias, **kw)


# --- request ----------------------------------------------------------------------


def test_bloques_imagen_con_su_src_y_referencias(llm, sdk):
    sdk.queue.append(sonnet())
    call(llm)
    (req,) = sdk.calls
    assert req["model"] == "claude-sonnet-5"
    assert req["max_tokens"] == 32000
    assert "stream" not in req  # se usa messages.stream, no create(stream=True)
    blocks = req["messages"][0]["content"]
    assert blocks[0]["type"] == "text" and "Ferretería Don Pepe" in blocks[0]["text"]
    texts = [b["text"] for b in blocks if b["type"] == "text"]
    # cada foto: texto con el src exacto inmediatamente antes de su imagen
    for src in ("fotos/ig/01.jpg", "fotos/ig/02.jpg"):
        i = next(i for i, b in enumerate(blocks) if b["type"] == "text" and f"src exacto: {src}" in b["text"])
        assert blocks[i + 1]["type"] == "image"
    assert [b["source"]["media_type"] for b in blocks if b["type"] == "image"] == [
        "image/jpeg", "image/png", "image/png",
    ]
    ref_i = next(i for i, b in enumerate(blocks) if b["type"] == "text" and b["text"].startswith("REFERENCIA 1"))
    assert blocks[ref_i + 1]["type"] == "image"
    assert any("no las copies" in t.lower() for t in texts)
    assert blocks[-1]["type"] == "text" and "<!doctype html>" in blocks[-1]["text"]


def test_system_cacheado_con_el_prompt(llm, sdk):
    sdk.queue.append(sonnet())
    call(llm)
    (req,) = sdk.calls
    (system,) = req["system"]
    assert system["cache_control"] == {"type": "ephemeral"}
    assert system["text"] == landing.load_landing_prompt().text


def test_foto_ilegible_igual_lista_su_src_sin_imagen(llm, sdk):
    sdk.queue.append(sonnet())
    call(llm, fotos=[("fotos/x/raro.bin", b"no-es-imagen")], referencias=[])
    blocks = sdk.calls[0]["messages"][0]["content"]
    assert not [b for b in blocks if b["type"] == "image"]
    assert any("fotos/x/raro.bin" in b["text"] for b in blocks if b["type"] == "text")


def test_sin_fotos_ni_referencias(llm, sdk):
    sdk.queue.append(sonnet())
    out = call(llm, fotos=[], referencias=[])
    blocks = sdk.calls[0]["messages"][0]["content"]
    assert all(b["type"] == "text" for b in blocks)
    assert out.html.startswith("<!doctype html>")


def test_previous_error_en_el_reintento(llm, sdk):
    sdk.queue.extend([sonnet(), sonnet()])
    call(llm)
    call(llm, previous_error="falta el meta noindex")
    primero = sdk.calls[0]["messages"][0]["content"][-1]["text"]
    segundo = sdk.calls[1]["messages"][0]["content"][-1]["text"]
    assert "falta el meta noindex" not in primero
    assert "falta el meta noindex" in segundo
    meta = ApiCost.objects.filter(concepto="landing_html").order_by("id")
    assert [m.metadata.get("reintento", False) for m in meta] == [False, True]


# --- salida -----------------------------------------------------------------------


def test_recorta_fences_y_texto_extra(llm, sdk):
    sdk.queue.append(sonnet(f"Acá está tu landing:\n```html\n{LANDING_OK}\n```\nListo, avisame si querés cambios."))
    out = call(llm)
    assert isinstance(out, GeneratedHtml)
    assert out.html == LANDING_OK
    assert out.model == "sonnet"


def test_extract_html_variantes():
    assert landing.extract_html("<!DOCTYPE HTML><html></html> chau") == "<!DOCTYPE HTML><html></html>"
    assert landing.extract_html("```\n<html lang='es'><body></body></HTML>\n```") == "<html lang='es'><body></body></HTML>"
    # respuesta cortada: sin </html> devuelve desde el doctype
    assert landing.extract_html("hola <!doctype html><html><body>cort") == "<!doctype html><html><body>cort"
    assert landing.extract_html("") == ""


def test_respuesta_cortada_por_max_tokens_avisa(llm, sdk, caplog):
    msg = sonnet("<!doctype html><html><body>cort")
    msg.stop_reason = "max_tokens"
    sdk.queue.append(msg)
    with caplog.at_level(logging.WARNING, logger="apps.llm.client"):
        out = call(llm)
    assert "</html>" not in out.html
    assert "max_tokens" in caplog.text


# --- costos -----------------------------------------------------------------------


def test_trackea_el_uso_real_y_devuelve_usd(llm, sdk):
    sdk.queue.append(sonnet(input_tokens=20_000, output_tokens=15_000, cache_write=5_000, cache_read=0))
    out = call(llm)
    # sonnet 2/10 por millón; cache write 1,25x
    esperado = 20_000 * 2 / 1e6 + 15_000 * 10 / 1e6 + 5_000 * 2.5 / 1e6
    assert out.usd == pytest.approx(esperado)
    (row,) = ApiCost.objects.filter(concepto="landing_html")
    assert row.proveedor == "anthropic" and float(row.usd) == pytest.approx(esperado)
    assert row.metadata["input_tokens"] == 20_000 and row.metadata["output_tokens"] == 15_000
    assert row.metadata["cache_write"] == 5_000
    assert row.metadata["modelo"] == "sonnet" and row.metadata["fotos"] == 2
    assert row.metadata["prompt_version"] == landing.load_landing_prompt().version


def test_sin_presupuesto_lanza_budget_exceeded_sin_llamar(llm, sdk):
    costs.track("anthropic:sonnet", "gasto previo", 10_000)
    with pytest.raises(BudgetExceeded):
        call(llm)
    assert sdk.calls == []
    assert not ApiCost.objects.filter(concepto="landing_html").exists()


def test_error_del_sdk_sube_y_no_registra_costo(db):
    from apps.llm.client import AnthropicLLMClient

    client = AnthropicLLMClient(client=FakeSDK(error=RuntimeError("api caída")))
    with pytest.raises(RuntimeError):
        client.generate_landing_html(LEAD, FOTOS, [])
    assert not ApiCost.objects.exists()


def test_stream_cortado_a_mitad_registra_el_estimado(db):
    # El request ya salió: Anthropic cobra lo generado aunque el stream se corte después.
    from apps.llm.client import AnthropicLLMClient

    from .conftest import FakeStream

    class Cortado(FakeStream):
        def get_final_message(self):
            raise ConnectionError("se cortó el stream")

    sdk = FakeSDK()
    sdk.messages.stream = lambda **kwargs: Cortado(make_message(model=kwargs["model"]))
    with pytest.raises(ConnectionError):
        AnthropicLLMClient(client=sdk).generate_landing_html(LEAD, FOTOS, [])
    (row,) = ApiCost.objects.filter(concepto="landing_html")
    assert row.usd > 0 and row.metadata["estimado"] is True and row.metadata["modelo"] == "sonnet"


def test_estimado_razonable():
    blocks, n = landing.build_content(LEAD, [(f"f/{i}.jpg", JPG) for i in range(10)], [PNG, PNG])
    est = landing.estimate_cost("sonnet", blocks, landing.load_landing_prompt().text, n)
    assert n == 12
    assert 0.2 < float(est) < 0.6  # ~USD 0,25–0,35 con 12 imágenes y 20k tokens de salida


# --- imágenes ---------------------------------------------------------------------


def test_shrink_sin_pillow_devuelve_tal_cual(monkeypatch):
    import builtins

    real = builtins.__import__

    def no_pil(name, *a, **k):
        if name == "PIL" or name.startswith("PIL."):
            raise ImportError(name)
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_pil)
    assert landing.shrink_image(JPG) == (JPG, "image/jpeg")
    assert landing.shrink_image(b"basura") is None
    assert landing.shrink_image(b"") is None


def test_shrink_achica_a_1024():
    Image = pytest.importorskip("PIL.Image")
    buf = io.BytesIO()
    Image.new("RGB", (3000, 1500), "red").save(buf, format="JPEG")
    data, media = landing.shrink_image(buf.getvalue())
    assert media == "image/jpeg"
    with Image.open(io.BytesIO(data)) as img:
        assert img.size == (1024, 512)
    small = io.BytesIO()
    Image.new("RGB", (200, 100), "blue").save(small, format="PNG")
    assert landing.shrink_image(small.getvalue()) == (small.getvalue(), "image/png")


def test_bloque_base64_es_la_imagen(llm, sdk):
    sdk.queue.append(sonnet())
    call(llm, fotos=[("fotos/ig/01.jpg", JPG)], referencias=[])
    img = next(b for b in sdk.calls[0]["messages"][0]["content"] if b["type"] == "image")
    assert base64.b64decode(img["source"]["data"]) == JPG
    json.dumps(sdk.calls[0]["messages"])  # serializable
