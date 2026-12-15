"""Control de calidad del render (2026-12): nada queda `listo` si el archivo salió mal.

Después del render y antes de marcar la pieza `listo`, se mira lo que de verdad quedó en disco:

- Cada archivo existe y no está vacío (un render cortado deja archivos de 0 bytes o ninguno).
- Placas PNG: 1080×1350 (carrusel) o 1080×1920 (historia), con Pillow.
- Reel MP4 (con `ffprobe`, si está instalado): 1080×1920, ~30 fps, duración igual a la suma de
  `duracion_s` del guion (±1,5 s) y, si el guion trae voz, una pista de audio.

Gratis y determinístico: no llama a ninguna API. Si `ffprobe` no está, el MP4 solo se revisa por tamaño.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
from pathlib import Path
from typing import Any

from django.conf import settings

log = logging.getLogger(__name__)

TAMANO = {"carrusel": (1080, 1350), "historia": (1080, 1920), "reel": (1080, 1920)}
MP4_MIN_BYTES = 20_000
TOLERANCIA_S = 1.5
FPS = 30


def _ffprobe(ruta: Path) -> dict[str, Any] | None:
    exe = shutil.which("ffprobe")
    if not exe:
        return None
    try:
        salida = subprocess.run(
            [exe, "-v", "error", "-show_entries", "stream=codec_type,width,height,avg_frame_rate:format=duration",
             "-of", "json", str(ruta)],
            capture_output=True, text=True, timeout=30, check=True,
        ).stdout
        return json.loads(salida)
    except (subprocess.SubprocessError, ValueError, OSError):
        return {"error": True}


def _fps(texto: str) -> float:
    try:
        num, _, den = str(texto).partition("/")
        return float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        return 0.0


def _revisar_mp4(ruta: Path, guion: dict[str, Any]) -> list[str]:
    if ruta.stat().st_size < MP4_MIN_BYTES:
        return [f"{ruta.name}: el video pesa {ruta.stat().st_size} bytes (render incompleto)"]
    info = _ffprobe(ruta)
    if info is None:
        return []
    if info.get("error"):
        return [f"{ruta.name}: el video no se puede leer (archivo roto)"]
    streams = info.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    problemas: list[str] = []
    if video is None:
        return [f"{ruta.name}: no tiene imagen"]
    ancho, alto = TAMANO["reel"]
    if (video.get("width"), video.get("height")) != (ancho, alto):
        problemas.append(f"{ruta.name}: mide {video.get('width')}×{video.get('height')} y debería ser {ancho}×{alto}")
    fps = _fps(video.get("avg_frame_rate", ""))
    if fps and abs(fps - FPS) > 0.5:
        problemas.append(f"{ruta.name}: va a {fps:g} fps y debería ir a {FPS}")
    esperado = sum(float(e.get("duracion_s") or 0) for e in guion.get("escenas") or [] if isinstance(e, dict))
    try:
        real = float((info.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        real = 0.0
    if esperado and abs(real - esperado) > TOLERANCIA_S:
        problemas.append(f"{ruta.name}: dura {real:.1f} s y el guion dice {esperado:.1f} s")
    if guion.get("audio") and not any(s.get("codec_type") == "audio" for s in streams):
        problemas.append(f"{ruta.name}: el guion tiene voz pero el video salió sin audio")
    return problemas


def _revisar_png(ruta: Path, formato: str) -> list[str]:
    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(ruta) as img:
            tam = img.size
    except (UnidentifiedImageError, OSError):
        return [f"{ruta.name}: la imagen no se puede abrir (archivo roto)"]
    esperado = TAMANO.get(formato)
    if esperado and tam != esperado:
        return [f"{ruta.name}: mide {tam[0]}×{tam[1]} y debería ser {esperado[0]}×{esperado[1]}"]
    return []


def revisar(guion: dict[str, Any], archivos: list[str], media_root: Path | None = None) -> list[str]:
    """Problemas de los archivos de un render (lista vacía = todo bien)."""
    raiz = Path(media_root or settings.MEDIA_ROOT)
    formato = str(guion.get("formato") or "")
    if not archivos:
        return ["el render no devolvió archivos"]
    problemas: list[str] = []
    for rel in archivos:
        ruta = raiz / rel
        if not ruta.is_file():
            problemas.append(f"{rel}: no existe")
            continue
        if ruta.stat().st_size == 0:
            problemas.append(f"{rel}: está vacío")
            continue
        sufijo = ruta.suffix.lower()
        if sufijo == ".mp4":
            problemas += _revisar_mp4(ruta, guion)
        elif sufijo == ".png":
            problemas += _revisar_png(ruta, formato)
    if formato == "reel" and not any(a.lower().endswith(".mp4") for a in archivos):
        problemas.append("el reel no tiene video")
    return problemas
