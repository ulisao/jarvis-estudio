"""Servicio TTS local: Piper + ffmpeg detrás de HTTP.

POST /speak   JSON {"text": "...", "format": "ogg" | "wav"}  (format opcional, ogg por defecto)
              -> audio/ogg (Opus, mono 48 kHz, apto nota de voz de Telegram) o audio/wav
GET  /health  -> {"ok": true, "voice": ...}

La voz se descarga de rhasspy/piper-voices (Hugging Face) a PIPER_VOICES_DIR (volumen)
en el primer arranque.
"""

import os
import subprocess
import tempfile
import urllib.request
import wave
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

VOICE = os.environ.get("PIPER_VOICE", "es_AR-daniela-high")
VOICES_DIR = Path(os.environ.get("PIPER_VOICES_DIR", "/voices"))
VOICES_BASE_URL = os.environ.get(
    "PIPER_VOICES_BASE_URL",
    "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0",
)
OPUS_BITRATE = os.environ.get("TTS_OPUS_BITRATE", "32k")
MAX_CHARS = int(os.environ.get("TTS_MAX_CHARS", "4000"))

app = FastAPI(title="jarvis-tts")
_voice = None


def voice_url(name: str, suffix: str) -> str:
    """es_AR-daniela-high -> <base>/es/es_AR/daniela/high/es_AR-daniela-high<suffix>."""
    locale, speaker, quality = name.split("-")
    lang = locale.split("_")[0]
    return f"{VOICES_BASE_URL}/{lang}/{locale}/{speaker}/{quality}/{name}{suffix}"


def ensure_voice() -> Path:
    VOICES_DIR.mkdir(parents=True, exist_ok=True)
    model = VOICES_DIR / f"{VOICE}.onnx"
    for suffix in (".onnx", ".onnx.json"):
        target = VOICES_DIR / f"{VOICE}{suffix}"
        if not target.exists():
            partial = target.with_name(target.name + ".part")
            urllib.request.urlretrieve(voice_url(VOICE, suffix), partial)
            partial.rename(target)
    return model


def get_voice():
    global _voice
    if _voice is None:
        from piper import PiperVoice

        _voice = PiperVoice.load(str(ensure_voice()))
    return _voice


def synthesize_wav(text: str, wav_path: str) -> None:
    voice = get_voice()
    with wave.open(wav_path, "wb") as wav_file:
        if hasattr(voice, "synthesize_wav"):  # piper-tts >= 1.3
            voice.synthesize_wav(text, wav_file)
        else:  # piper-tts 1.2
            voice.synthesize(text, wav_file)


def wav_to_ogg(wav_path: str, ogg_path: str) -> None:
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error", "-i", wav_path,
            "-ac", "1", "-ar", "48000", "-c:a", "libopus", "-b:a", OPUS_BITRATE,
            "-application", "voip", ogg_path,
        ],
        check=True,
    )


@app.on_event("startup")
def _warmup():
    get_voice()


@app.get("/health")
def health():
    return {"ok": True, "voice": VOICE}


class SpeakIn(BaseModel):
    text: str
    format: str = "ogg"


@app.post("/speak")
def speak(body: SpeakIn):
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="texto vacío")
    if len(text) > MAX_CHARS:
        raise HTTPException(status_code=413, detail="texto demasiado largo")
    if body.format not in ("ogg", "wav"):
        raise HTTPException(status_code=400, detail="format debe ser ogg o wav")

    with tempfile.TemporaryDirectory() as tmp:
        wav_path = os.path.join(tmp, "out.wav")
        synthesize_wav(text, wav_path)
        if body.format == "wav":
            return Response(Path(wav_path).read_bytes(), media_type="audio/wav")
        ogg_path = os.path.join(tmp, "out.ogg")
        try:
            wav_to_ogg(wav_path, ogg_path)
        except subprocess.CalledProcessError as exc:
            raise HTTPException(status_code=500, detail=f"ffmpeg falló: {exc}")
        return Response(Path(ogg_path).read_bytes(), media_type="audio/ogg")
