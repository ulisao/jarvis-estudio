import os
from io import StringIO

import httpx
import pytest
import respx
from django.core.management import CommandError, call_command

from apps.personal import voice

STT = "http://stt:8000"
TTS = "http://tts:8000"
FAKE_OGG = b"OggS\x00\x02" + b"\x00" * 64


@pytest.fixture(autouse=True)
def _default_urls(settings, monkeypatch):
    for name in ("STT_URL", "TTS_URL"):
        if hasattr(settings, name):
            delattr(settings, name)
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def audio(tmp_path):
    path = tmp_path / "nota.ogg"
    path.write_bytes(FAKE_OGG)
    return path


# --- transcribe -----------------------------------------------------------------

@respx.mock
def test_transcribe_sends_bytes_and_returns_text(audio):
    route = respx.post(f"{STT}/transcribe").mock(
        return_value=httpx.Response(200, json={
            "text": "  recordame el TP del jueves ", "language": "es",
            "duration": 3.2, "elapsed": 1.1, "model": "small",
        })
    )
    assert voice.transcribe(str(audio)) == "recordame el TP del jueves"
    req = route.calls.last.request
    assert req.content == FAKE_OGG
    assert req.url.params["language"] == "es"


@respx.mock
def test_transcribe_accepts_path_object(audio):
    respx.post(f"{STT}/transcribe").mock(return_value=httpx.Response(200, json={"text": "hola"}))
    assert voice.transcribe(audio) == "hola"


@respx.mock
def test_transcribe_http_error_raises_voice_error(audio):
    respx.post(f"{STT}/transcribe").mock(return_value=httpx.Response(422, json={"detail": "x"}))
    with pytest.raises(voice.VoiceError, match="422"):
        voice.transcribe(audio)


@respx.mock
def test_transcribe_service_down_raises_voice_error(audio):
    respx.post(f"{STT}/transcribe").mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(voice.VoiceError, match="stt no disponible"):
        voice.transcribe(audio)


@respx.mock
def test_transcribe_timeout_raises_voice_error(audio):
    respx.post(f"{STT}/transcribe").mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(voice.VoiceError):
        voice.transcribe(audio)


def test_transcribe_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        voice.transcribe(tmp_path / "no-existe.ogg")


# --- speak ----------------------------------------------------------------------

@respx.mock
def test_speak_writes_ogg_and_returns_path(tmp_path):
    route = respx.post(f"{TTS}/speak").mock(
        return_value=httpx.Response(200, content=FAKE_OGG, headers={"Content-Type": "audio/ogg"})
    )
    path = voice.speak("Listo, lo agendé.", out_dir=tmp_path)
    assert path.endswith(".ogg")
    assert os.path.dirname(path) == str(tmp_path)
    with open(path, "rb") as fh:
        assert fh.read() == FAKE_OGG
    import json
    assert json.loads(route.calls.last.request.content) == {"text": "Listo, lo agendé.", "format": "ogg"}


@respx.mock
def test_speak_rejects_non_ogg_response(tmp_path):
    respx.post(f"{TTS}/speak").mock(return_value=httpx.Response(200, content=b"RIFF...."))
    with pytest.raises(voice.VoiceError, match="ogg"):
        voice.speak("hola", out_dir=tmp_path)
    assert list(tmp_path.iterdir()) == []


@respx.mock
def test_speak_http_error_raises_voice_error():
    respx.post(f"{TTS}/speak").mock(return_value=httpx.Response(500, text="boom"))
    with pytest.raises(voice.VoiceError, match="500"):
        voice.speak("hola")


@respx.mock
def test_speak_service_down_raises_voice_error():
    respx.post(f"{TTS}/speak").mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(voice.VoiceError, match="tts no disponible"):
        voice.speak("hola")


def test_speak_empty_text_raises():
    with pytest.raises(ValueError):
        voice.speak("   ")


# --- URLs -----------------------------------------------------------------------

def test_urls_default_to_compose_services():
    assert voice.stt_url() == STT
    assert voice.tts_url() == TTS


def test_urls_from_env(monkeypatch):
    monkeypatch.setenv("STT_URL", "http://otro:9000/")
    monkeypatch.setenv("TTS_URL", "http://otro:9001")
    assert voice.stt_url() == "http://otro:9000"
    assert voice.tts_url() == "http://otro:9001"


def test_settings_win_over_env(settings, monkeypatch):
    monkeypatch.setenv("STT_URL", "http://env:1")
    settings.STT_URL = "http://settings:2"
    assert voice.stt_url() == "http://settings:2"


@respx.mock
def test_custom_url_is_used(settings, audio):
    settings.STT_URL = "http://whisper.local:8123"
    respx.post("http://whisper.local:8123/transcribe").mock(
        return_value=httpx.Response(200, json={"text": "ok"})
    )
    assert voice.transcribe(audio) == "ok"


# --- voice_selftest -------------------------------------------------------------

@respx.mock
def test_selftest_fast_reports_ok():
    respx.post(f"{TTS}/speak").mock(return_value=httpx.Response(200, content=FAKE_OGG))
    respx.post(f"{STT}/transcribe").mock(return_value=httpx.Response(200, json={
        "text": "Buen día, Ulises.", "language": "es", "duration": 30.0,
        "elapsed": 9.0, "model": "small",
    }))
    out = StringIO()
    call_command("voice_selftest", stdout=out)
    text = out.getvalue()
    assert "OK" in text
    assert "30.0 s" in text
    assert "small" in text


@respx.mock
def test_selftest_slow_suggests_base():
    respx.post(f"{TTS}/speak").mock(return_value=httpx.Response(200, content=FAKE_OGG))
    respx.post(f"{STT}/transcribe").mock(return_value=httpx.Response(200, json={
        "text": "x", "language": "es", "duration": 30.0, "elapsed": 20.0, "model": "small",
    }))
    out = StringIO()
    call_command("voice_selftest", stdout=out)
    assert "WHISPER_MODEL=base" in out.getvalue()


@respx.mock
def test_selftest_service_down_is_command_error():
    respx.post(f"{TTS}/speak").mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(CommandError):
        call_command("voice_selftest", stdout=StringIO())
