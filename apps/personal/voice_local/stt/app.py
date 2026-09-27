"""Servicio STT local: faster-whisper detrás de HTTP.

POST /transcribe  cuerpo = bytes del audio (ogg/opus, wav, mp3...; PyAV decodifica)
                  -> {"text", "language", "duration", "elapsed", "model"}
GET  /health      -> {"ok": true, "model": ...}

El modelo se descarga a WHISPER_DOWNLOAD_ROOT (volumen) en el primer arranque.
"""

import os
import tempfile
import time

from fastapi import FastAPI, HTTPException, Request

MODEL_NAME = os.environ.get("WHISPER_MODEL", "small")
LANGUAGE = os.environ.get("WHISPER_LANGUAGE", "es")
DEVICE = os.environ.get("WHISPER_DEVICE", "cpu")
COMPUTE_TYPE = os.environ.get("WHISPER_COMPUTE_TYPE", "int8")
BEAM_SIZE = int(os.environ.get("WHISPER_BEAM_SIZE", "5"))
CPU_THREADS = int(os.environ.get("WHISPER_CPU_THREADS", "0"))
DOWNLOAD_ROOT = os.environ.get("WHISPER_DOWNLOAD_ROOT", "/models")
MAX_BYTES = int(os.environ.get("STT_MAX_BYTES", str(25 * 1024 * 1024)))

app = FastAPI(title="jarvis-stt")
_model = None


def get_model():
    global _model
    if _model is None:
        from faster_whisper import WhisperModel

        _model = WhisperModel(
            MODEL_NAME,
            device=DEVICE,
            compute_type=COMPUTE_TYPE,
            cpu_threads=CPU_THREADS,
            download_root=DOWNLOAD_ROOT,
        )
    return _model


@app.on_event("startup")
def _warmup():
    get_model()


@app.get("/health")
def health():
    return {"ok": True, "model": MODEL_NAME, "language": LANGUAGE}


@app.post("/transcribe")
async def transcribe(request: Request):
    data = await request.body()
    if not data:
        raise HTTPException(status_code=400, detail="audio vacío")
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="audio demasiado grande")

    language = request.query_params.get("language", LANGUAGE)
    with tempfile.NamedTemporaryFile(suffix=".audio") as tmp:
        tmp.write(data)
        tmp.flush()
        start = time.perf_counter()
        try:
            segments, info = get_model().transcribe(
                tmp.name, language=language, beam_size=BEAM_SIZE
            )
            text = " ".join(s.text.strip() for s in segments).strip()
        except Exception as exc:  # audio corrupto, formato raro, etc.
            raise HTTPException(status_code=422, detail=f"no se pudo transcribir: {exc}")
        elapsed = time.perf_counter() - start

    return {
        "text": text,
        "language": info.language,
        "duration": round(info.duration, 2),
        "elapsed": round(elapsed, 2),
        "model": MODEL_NAME,
    }
