"""Reels animados con voz (2026-12): ElevenLabs con tiempos por palabra, duraciones y pipeline."""

import base64
import json
from decimal import Decimal

import httpx
import pytest

from apps.marketing import contexto, estrategia, pipeline, voz
from apps.marketing.models import RenderPieza
from core import costs
from core.contracts.guion import validar_guion

from .conftest import EJEMPLOS, crear_pieza

pytestmark = pytest.mark.django_db
R = RenderPieza.Estado


def guion_reel():
    g = json.loads((EJEMPLOS / "reel-voz-turnos.json").read_text(encoding="utf-8"))
    del g["audio"]
    return g


def alineacion(texto, por_char=0.05):
    chars = list(texto)
    return {
        "characters": chars,
        "character_start_times_seconds": [i * por_char for i in range(len(chars))],
        "character_end_times_seconds": [(i + 1) * por_char for i in range(len(chars))],
    }


@pytest.fixture
def eleven(settings, rx):
    settings.ELEVENLABS_API_KEY = "clave-de-prueba"
    settings.ELEVENLABS_VOICE_ID = "voz123"
    pedidos = []

    def responder(request):
        body = json.loads(request.content)
        pedidos.append(body)
        return httpx.Response(200, json={
            "audio_base64": base64.b64encode(b"ID3mp3falso").decode(),
            "alignment": alineacion(body["text"]),
        })

    rx.post("https://api.elevenlabs.io/v1/text-to-speech/voz123/with-timestamps").mock(side_effect=responder)
    return pedidos


def test_palabras_de_la_alineacion():
    p = voz.palabras_de(alineacion("Hola che, todo bien"))
    assert [x["w"] for x in p] == ["Hola", "che,", "todo", "bien"]
    assert p[1]["t"] == pytest.approx(0.25)


def test_duraciones_siguen_la_voz_con_minimo_y_cola():
    d = voz.duraciones([2.0, 2.5, 6.0])
    assert d[0] == pytest.approx(2.15)
    assert d[1] == pytest.approx(voz.MIN_ESCENA_S)  # la narración era muy corta
    assert sum(d) == pytest.approx(6.0 + voz.COLA_S)


def test_locutar_guarda_mp3_y_arma_audio(activo, eleven, tmp_path):
    g = guion_reel()
    out = voz.locutar(g, tmp_path / "pieza", 3)
    assert (tmp_path / "pieza" / "voz-v3.mp3").read_bytes() == b"ID3mp3falso"
    assert out["audio"]["archivo"] == "voz-v3.mp3" and out["audio"]["palabras"][0]["w"] == "Te"
    texto = eleven[0]["text"]
    assert "*" not in texto and texto.startswith("Te escriben para pedir un turno")
    assert validar_guion(out) == []
    assert costs.month_by_provider()["elevenlabs"] > 0


def test_locutar_sin_presupuesto(activo, eleven, settings, tmp_path):
    from core.contracts import BudgetExceeded

    settings.ELEVENLABS_TOPE_MENSUAL_USD = 0
    with pytest.raises(BudgetExceeded):
        voz.locutar(guion_reel(), tmp_path, 1)
    assert eleven == []


def test_sin_voz_usa_la_narracion_de_subtitulo():
    out = voz.sin_voz(guion_reel())
    assert all(0 < len(e["subtitulo"]) <= 70 for e in out["escenas"])


def test_pipeline_reel_con_voz(activo, llm, renderer, notifier, eleven):
    llm.guiones = [guion_reel()]
    p = crear_pieza("Turnos que se pierden", formato="reel")
    r = pipeline.generar(p.pk)
    assert r.estado == R.LISTO, r.error
    guion_render = renderer.calls[0][0]
    assert guion_render["audio"]["archivo"] == "voz-v1.mp3"
    assert r.guion["audio"]["archivo"] == "voz-v1.mp3"
    assert (contexto.carpeta_pieza(p.pk) / "voz-v1.mp3").exists()


def test_pipeline_reel_sin_clave_sale_con_subtitulos(activo, llm, renderer, notifier, settings):
    settings.ELEVENLABS_API_KEY = ""
    llm.guiones = [guion_reel()]
    p = crear_pieza("Reel mudo", formato="reel")
    r = pipeline.generar(p.pk)
    assert r.estado == R.LISTO
    assert "audio" not in renderer.calls[0][0]
    assert all(e.get("subtitulo") for e in renderer.calls[0][0]["escenas"])


def test_pipeline_reel_si_falla_la_voz_sigue_sin_voz(activo, llm, renderer, notifier, settings, rx):
    settings.ELEVENLABS_API_KEY, settings.ELEVENLABS_VOICE_ID = "k", "v"
    rx.post("https://api.elevenlabs.io/v1/text-to-speech/v/with-timestamps").mock(return_value=httpx.Response(401))
    llm.guiones = [guion_reel()]
    r = pipeline.generar(crear_pieza("Reel", formato="reel").pk)
    assert r.estado == R.LISTO and "audio" not in r.guion
    assert any("sin voz" in m.text for m in notifier.sent)


def test_ideas_de_reel_se_aceptan_y_cuentan_para_no_repetir():
    idea = {"idea": "Cuánto te cuesta contestar tarde", "pilar": "educacion", "formato": "reel",
            "objetivo": "descubrimiento", "tema": "turnos", "por_que": "x"}
    aceptadas, _ = estrategia.filtrar_ideas([idea], 1)
    assert aceptadas == [idea]
    crear_pieza("Un reel viejo", formato="reel", tema="otro")
    assert [x["formato"] for x in contexto.piezas_existentes()] == ["reel"]
