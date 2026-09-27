"""Voz local (4.P4): clientes HTTP de los servicios `stt` (faster-whisper) y `tts` (Piper).

Uso típico (4.T2, audios de Telegram):

    from apps.personal.voice import transcribe, speak
    texto = transcribe("/tmp/audio.ogg")        # .ogg/opus, wav, mp3...
    ogg = speak("Listo, lo agendé.")            # ruta a un .ogg Opus (nota de voz)
    ...enviar con bot.send_voice(open(ogg, "rb"))...
    os.remove(ogg)                              # el llamador borra el archivo

URLs: `settings.STT_URL` / `settings.TTS_URL` si existen, si no la variable de entorno,
si no `http://stt:8000` / `http://tts:8000` (red interna de compose).
"""

import os
import tempfile
from pathlib import Path

import httpx
from django.conf import settings

DEFAULT_STT_URL = "http://stt:8000"
DEFAULT_TTS_URL = "http://tts:8000"

# Whisper en CPU puede tardar; la conexión debe fallar rápido si el servicio no está.
STT_TIMEOUT = httpx.Timeout(120.0, connect=5.0)
TTS_TIMEOUT = httpx.Timeout(60.0, connect=5.0)


class VoiceError(RuntimeError):
    """El servicio de voz no respondió o devolvió un error."""


def _url(name: str, default: str) -> str:
    value = getattr(settings, name, "") or os.environ.get(name, "") or default
    return value.rstrip("/")


def stt_url() -> str:
    return _url("STT_URL", DEFAULT_STT_URL)


def tts_url() -> str:
    return _url("TTS_URL", DEFAULT_TTS_URL)


def transcribe_detail(audio_path, language: str = "es") -> dict:
    """Como `transcribe` pero devuelve todo el JSON del servicio
    (`text`, `language`, `duration`, `elapsed`, `model`)."""
    data = Path(audio_path).read_bytes()
    try:
        resp = httpx.post(
            f"{stt_url()}/transcribe",
            content=data,
            params={"language": language},
            headers={"Content-Type": "application/octet-stream"},
            timeout=STT_TIMEOUT,
        )
    except httpx.HTTPError as exc:
        raise VoiceError(f"stt no disponible: {exc}") from exc
    if resp.status_code != 200:
        raise VoiceError(f"stt respondió {resp.status_code}: {resp.text[:200]}")
    return resp.json()


def transcribe(audio_path) -> str:
    """Transcribe un audio (ruta local) a texto en español."""
    return transcribe_detail(audio_path)["text"].strip()


def speak(text: str, out_dir=None) -> str:
    """Sintetiza `text` con Piper y devuelve la ruta de un .ogg Opus nuevo.

    El archivo queda en `out_dir` (o el temp del sistema); borrarlo es cosa del llamador.
    """
    if not text or not text.strip():
        raise ValueError("speak: texto vacío")
    try:
        resp = httpx.post(
            f"{tts_url()}/speak",
            json={"text": text, "format": "ogg"},
            timeout=TTS_TIMEOUT,
        )
    except httpx.HTTPError as exc:
        raise VoiceError(f"tts no disponible: {exc}") from exc
    if resp.status_code != 200:
        raise VoiceError(f"tts respondió {resp.status_code}: {resp.text[:200]}")
    if not resp.content.startswith(b"OggS"):
        raise VoiceError("tts no devolvió un .ogg válido")

    fd, path = tempfile.mkstemp(prefix="jarvis-tts-", suffix=".ogg", dir=out_dir)
    with os.fdopen(fd, "wb") as fh:
        fh.write(resp.content)
    return path
