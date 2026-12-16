"""Reels animados con voz (2026-12): voz gratis (Piper local o Google TTS), tiempos por palabra con
Whisper, duraciones y pipeline."""

import base64
import json
import re

import httpx
import pytest

from apps.marketing import contexto, estrategia, pipeline, voz
from apps.marketing.models import RenderPieza
from core.contracts.guion import validar_guion

from .conftest import EJEMPLOS, crear_pieza

pytestmark = pytest.mark.django_db
R = RenderPieza.Estado


def guion_reel():
    g = json.loads((EJEMPLOS / "reel-voz-turnos.json").read_text(encoding="utf-8"))
    del g["audio"]
    return g


def oido_de(texto, por_palabra=0.3, errores=None):
    """Lo que "oye" Whisper: las palabras del texto, 0,3 s cada una, con algunos errores."""
    out = []
    for i, w in enumerate(texto.split()):
        w = (errores or {}).get(w, w)
        out.append((round(i * por_palabra, 2), round(i * por_palabra + por_palabra - 0.05, 2), w))
    return out


@pytest.fixture
def google(settings, rx, monkeypatch):
    settings.VOZ_MOTOR = "google"
    settings.GOOGLE_TTS_API_KEY = "clave-de-prueba"
    pedidos = []

    def responder(request):
        body = json.loads(request.content)
        pedidos.append(body)
        return httpx.Response(200, json={"audioContent": base64.b64encode(b"ID3mp3falso").decode()})

    rx.post(voz.GOOGLE_URL).mock(side_effect=responder)
    monkeypatch.setattr(voz, "oir", lambda ruta: oido_de(pedidos[-1]["input"]["text"]))
    return pedidos


def test_disponible_segun_motor(settings):
    settings.VOZ_MOTOR = ""
    assert not voz.disponible()
    settings.VOZ_MOTOR, settings.GOOGLE_TTS_API_KEY = "google", ""
    assert not voz.disponible()
    settings.GOOGLE_TTS_API_KEY = "k"
    assert voz.disponible()


def test_alinear_usa_las_palabras_del_guion_aunque_whisper_se_equivoque():
    palabras = "tus clientes reservan solos y cobrás la seña".split()
    oido = oido_de("tus clientes beserban solo si corras las cenas")
    t = voz.alinear(palabras, oido)
    assert [x.w for x in t] == palabras
    assert t[2].inicio == pytest.approx(0.6, abs=0.1)  # "reservan" cae donde Whisper oyó "beserban"
    assert t[-1].inicio == pytest.approx(2.1, abs=0.2)
    assert all(a.inicio <= b.inicio for a, b in zip(t, t[1:]))


def test_alinear_palabra_no_reconocida_queda_entre_vecinas():
    t = voz.alinear(["Hola", "—", "che"], [(0.0, 0.4, "Hola"), (0.6, 0.9, "che")])
    assert t[0].inicio == 0.0 and t[2].inicio == pytest.approx(0.6)
    assert 0.0 <= t[1].inicio <= 0.6


def test_alinear_sin_lo_oido_falla():
    with pytest.raises(voz.VozError):
        voz.alinear(["hola"], [])


def test_duraciones_siguen_la_voz_con_minimo_y_cola():
    d = voz.duraciones([2.0, 2.5, 6.0])
    assert d[0] == pytest.approx(2.15)
    assert d[1] == pytest.approx(voz.MIN_ESCENA_S)  # la narración era muy corta
    assert sum(d) == pytest.approx(6.0 + voz.COLA_S)


def test_locutar_guarda_mp3_y_arma_audio(google, tmp_path):
    g = guion_reel()
    out = voz.locutar(g, tmp_path / "pieza", 3)
    assert (tmp_path / "pieza" / "voz-v3.mp3").read_bytes() == b"ID3mp3falso"
    assert out["audio"]["archivo"] == "voz-v3.mp3" and out["audio"]["palabras"][0]["w"] == "Te"
    texto = google[0]["input"]["text"]
    assert "*" not in texto and texto.startswith("Te escriben para pedir un turno")
    assert google[0]["voice"] == {"languageCode": "es-US", "name": "es-US-Chirp3-HD-Charon"}
    assert len(out["audio"]["palabras"]) == len(texto.split())
    # cada escena dura lo que su narración (0,3 s por palabra) y la última deja la cola
    n0 = len(re.sub(r"\s+", " ", g["escenas"][0]["narracion"].replace("*", "")).strip().split())
    assert out["escenas"][0]["duracion_s"] == pytest.approx(max(voz.MIN_ESCENA_S, n0 * 0.3 - 0.05 + 0.15), abs=0.02)
    assert validar_guion(out) == []


def test_locutar_con_piper(settings, monkeypatch, tmp_path):
    settings.VOZ_MOTOR = "piper"
    textos = []

    def con_piper(texto, wav):
        textos.append(texto)
        wav.write_bytes(b"RIFFwav")

    monkeypatch.setattr(voz, "_con_piper", con_piper)
    monkeypatch.setattr(voz, "_a_mp3", lambda o, d: d.write_bytes(b"ID3" + o.read_bytes()))
    monkeypatch.setattr(voz, "oir", lambda ruta: oido_de(textos[-1]))
    out = voz.locutar(guion_reel(), tmp_path, 2)
    assert (tmp_path / "voz-v2.mp3").read_bytes() == b"ID3RIFFwav"
    assert validar_guion(out) == []


def test_modelo_piper_se_baja_una_vez(settings, rx, tmp_path):
    settings.VOZ_MODELOS_DIR = str(tmp_path)
    base = "https://huggingface.co/rhasspy/piper-voices/resolve/main/es/es_MX/ald/medium/es_MX-ald-medium.onnx"
    r1 = rx.get(base + ".json").mock(return_value=httpx.Response(200, content=b"{}"))
    r2 = rx.get(base).mock(return_value=httpx.Response(200, content=b"onnx"))
    assert voz.modelo_piper().read_bytes() == b"onnx"
    voz.modelo_piper()
    assert r1.call_count == 1 and r2.call_count == 1


def test_google_error_es_voz_error(settings, rx, tmp_path):
    settings.VOZ_MOTOR, settings.GOOGLE_TTS_API_KEY = "google", "k"
    rx.post(voz.GOOGLE_URL).mock(return_value=httpx.Response(403, text="billing"))
    with pytest.raises(voz.VozError, match="403"):
        voz.sintetizar("hola", tmp_path / "v.mp3")


def test_sin_voz_usa_la_narracion_de_subtitulo():
    out = voz.sin_voz(guion_reel())
    assert all(len(e.get("subtitulo", "")) <= 70 for e in out["escenas"])
    assert out["escenas"][-1]["subtitulo"]  # el cierre dice más que la pantalla


def test_pipeline_reel_con_voz(activo, llm, renderer, notifier, google):
    llm.guiones = [guion_reel()]
    p = crear_pieza("Turnos que se pierden", formato="reel")
    r = pipeline.generar(p.pk)
    assert r.estado == R.LISTO, r.error
    guion_render = renderer.calls[0][0]
    assert guion_render["audio"]["archivo"] == "voz-v1.mp3"
    assert r.guion["audio"]["archivo"] == "voz-v1.mp3"
    assert (contexto.carpeta_pieza(p.pk) / "voz-v1.mp3").exists()


def test_pipeline_reel_sin_clave_sale_con_subtitulos(activo, llm, renderer, notifier, settings):
    settings.VOZ_MOTOR = ""
    llm.guiones = [guion_reel()]
    p = crear_pieza("Reel mudo", formato="reel")
    r = pipeline.generar(p.pk)
    assert r.estado == R.LISTO
    assert "audio" not in renderer.calls[0][0]
    assert renderer.calls[0][0]["escenas"][-1].get("subtitulo")


def test_pipeline_reel_si_falla_la_voz_sigue_sin_voz(activo, llm, renderer, notifier, settings, rx):
    settings.VOZ_MOTOR, settings.GOOGLE_TTS_API_KEY = "google", "k"
    rx.post(voz.GOOGLE_URL).mock(return_value=httpx.Response(401))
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


# --- Gemini (voz con emoción) y modo auto -------------------------------------------------


def _gemini_ok(pcm=b"\x00\x01" * 2400):
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"inlineData": {
        "mimeType": "audio/L16;codec=pcm;rate=24000", "data": base64.b64encode(pcm).decode()}}]}}]})


@pytest.fixture
def mp3_falso(monkeypatch):
    """ffmpeg no hace falta en los tests: el "mp3" es el wav con un prefijo."""
    monkeypatch.setattr(voz, "_a_mp3", lambda o, d: d.write_bytes(b"ID3" + o.read_bytes()))


def test_gemini_pide_estilo_y_arma_wav(settings, rx, tmp_path, mp3_falso):
    import wave

    settings.VOZ_MOTOR, settings.GEMINI_API_KEY = "gemini", "k"
    ruta = rx.post(voz.GEMINI_URL.format(modelo=settings.GEMINI_TTS_MODELO)).mock(return_value=_gemini_ok())
    assert voz.sintetizar("Hola che", tmp_path / "v.mp3") == "gemini"
    body = json.loads(ruta.calls[0].request.content)
    texto = body["contents"][0]["parts"][0]["text"]
    assert "con ganas" in texto and texto.endswith("Hola che")
    assert body["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] == "Achird"
    assert ruta.calls[0].request.headers["x-goog-api-key"] == "k"
    data = (tmp_path / "v.mp3").read_bytes()
    assert data[:3] == b"ID3" and data[3:7] == b"RIFF"
    (tmp_path / "w.wav").write_bytes(data[3:])
    with wave.open(str(tmp_path / "w.wav")) as w:
        assert w.getframerate() == 24000 and w.getnchannels() == 1


def test_auto_sin_clave_usa_piper(settings, monkeypatch, tmp_path, mp3_falso):
    settings.VOZ_MOTOR, settings.GEMINI_API_KEY = "auto", ""
    monkeypatch.setattr(voz, "_con_piper", lambda texto, wav: wav.write_bytes(b"RIFFpiper"))
    assert voz.sintetizar("hola", tmp_path / "v.mp3") == "piper"


def test_auto_si_gemini_falla_sigue_con_piper(settings, rx, monkeypatch, tmp_path, mp3_falso):
    settings.VOZ_MOTOR, settings.GEMINI_API_KEY = "auto", "k"
    rx.post(voz.GEMINI_URL.format(modelo=settings.GEMINI_TTS_MODELO)).mock(return_value=httpx.Response(429))
    monkeypatch.setattr(voz, "_con_piper", lambda texto, wav: wav.write_bytes(b"RIFFpiper"))
    assert voz.sintetizar("hola", tmp_path / "v.mp3") == "piper"
    assert (tmp_path / "v.mp3").read_bytes() == b"ID3RIFFpiper"


def test_gemini_error_sin_respaldo(settings, rx, tmp_path):
    settings.VOZ_MOTOR, settings.GEMINI_API_KEY = "gemini", "k"
    rx.post(voz.GEMINI_URL.format(modelo=settings.GEMINI_TTS_MODELO)).mock(return_value=httpx.Response(429, text="cuota"))
    with pytest.raises(voz.VozError, match="429"):
        voz.sintetizar("hola", tmp_path / "v.mp3")


# --- subtítulos solo donde hacen falta -----------------------------------------------------


def test_cobertura_numeros_en_palabras_y_pesos():
    pantalla = "Si te pasa 4 veces por día $32.000 que no entran"
    narr = "Si te pasa cuatro veces por día, son treinta y dos mil pesos que no entran."
    assert voz.cobertura(narr, pantalla) >= 0.8


def test_cobertura_baja_si_la_voz_cuenta_otra_cosa():
    assert voz.cobertura("Con una agenda online el cliente reserva solo y le llega el recordatorio", "¿Te pasa?") < 0.3


def test_escenas_sin_subtitulos_del_ejemplo():
    g = guion_reel()
    sobran = voz.escenas_sin_subtitulos(g)
    assert 2 in sobran  # número: la pantalla dice lo mismo que la voz
    assert len(g["escenas"]) - 1 not in sobran  # cierre: la voz dice más que "¿Te pasa? Escribinos"


def test_texto_en_pantalla_ignora_narracion_y_estilos():
    e = {"componente": "numero", "valor": 32000, "texto": "que *no* entran", "tono": "pierde",
         "narracion": "otra cosa", "duracion_s": 3}
    assert voz.texto_en_pantalla(e) == "32000 que no entran"


def test_locutar_marca_escenas_sin_subtitulos(google, tmp_path):
    out = voz.locutar(guion_reel(), tmp_path, 1)
    assert out["audio"]["sin_subtitulos"] == voz.escenas_sin_subtitulos(guion_reel())
    assert validar_guion(out) == []


def test_sin_voz_no_pone_subtitulo_donde_la_pantalla_alcanza():
    out = voz.sin_voz(guion_reel())
    sobran = voz.escenas_sin_subtitulos(guion_reel())
    for i, e in enumerate(out["escenas"]):
        assert bool(e.get("subtitulo")) == (i not in sobran)


def test_estilo_pide_hombre_informal_y_no_publicitario():
    assert "pibe" in voz.ESTILO and "informal" in voz.ESTILO and "publicitario" in voz.ESTILO


def test_si_gemini_falla_avisa_en_el_panel(settings, rx, monkeypatch, tmp_path, mp3_falso, notifier):
    settings.VOZ_MOTOR, settings.GEMINI_API_KEY = "auto", "k"
    rx.post(voz.GEMINI_URL.format(modelo=settings.GEMINI_TTS_MODELO)).mock(return_value=httpx.Response(429, text="cuota"))
    monkeypatch.setattr(voz, "_con_piper", lambda texto, wav: wav.write_bytes(b"RIFFpiper"))
    voz.sintetizar("hola", tmp_path / "v.mp3")
    voz.sintetizar("hola", tmp_path / "v.mp3")
    avisos = [m.text for m in notifier.sent if "Gemini falló" in m.text]
    assert len(avisos) == 1 and "429" in avisos[0]


def test_carpeta_modelos_cae_a_otra_si_la_configurada_no_se_puede_crear(tmp_path, monkeypatch):
    """2026-12-15: /app (repo montado del host) no era escribible y el reel moría con
    PermissionError al crear /app/.cache/whisper."""
    from pathlib import Path

    from apps.marketing import video

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    bloqueada = tmp_path / "bloqueada"
    real_mkdir = Path.mkdir

    def mkdir(self, *a, **k):
        if bloqueada in (self, *self.parents):
            raise PermissionError(13, "Permission denied", str(self))
        return real_mkdir(self, *a, **k)

    monkeypatch.setattr(Path, "mkdir", mkdir)
    d = video.carpeta_modelos(bloqueada / "whisper", "whisper")
    assert d == tmp_path / "home" / ".cache" / "jarvis" / "whisper"
    assert d.is_dir()
    assert video.carpeta_modelos(tmp_path / "ok", "whisper") == tmp_path / "ok"
