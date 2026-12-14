"""Voz de los reels automáticos (2026-12): ElevenLabs, con el tiempo de cada palabra.

`locutar(guion, carpeta, version)` junta la `narracion` de las escenas en un solo texto (suena más
natural que escena por escena), pide el audio con tiempos por carácter y:

- guarda `voz-v<version>.mp3` en la carpeta de la pieza (el render lo copia al bundle);
- arma `audio = {archivo, palabras: [{w, t}]}` para los subtítulos palabra por palabra;
- recalcula la `duracion_s` de cada escena para que dure lo que dura su narración.

Costo: ~USD 0,08 cada 1000 caracteres (Multilingual v2; un reel de 30 s ≈ 450 caracteres ≈ USD 0,04).
Pasa por `core.costs` con tope propio `ELEVENLABS_TOPE_MENSUAL_USD`. Sin clave, `disponible()` es
False y el reel sale sin voz (con la narración como subtítulo).
"""

from __future__ import annotations

import base64
import logging
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
from django.conf import settings

from core import costs
from core.contracts import BudgetExceeded

log = logging.getLogger(__name__)

URL = "https://api.elevenlabs.io/v1/text-to-speech/{voz}/with-timestamps"
USD_POR_MIL = Decimal("0.08")
COLA_S = 0.9  # silencio al final del reel (el cierre respira)
PAUSA_ENTRE_ESCENAS_S = 0.15
MIN_ESCENA_S = 1.5
MAX_ESCENA_S = 15.0
TIMEOUT_S = 120


class VozError(RuntimeError):
    pass


def disponible() -> bool:
    return bool(getattr(settings, "ELEVENLABS_API_KEY", "") and getattr(settings, "ELEVENLABS_VOICE_ID", ""))


def estimar_usd(texto: str) -> Decimal:
    return (Decimal(len(texto)) / 1000 * USD_POR_MIL).quantize(Decimal("0.000001"))


def _pedir(texto: str) -> dict[str, Any]:
    url = URL.format(voz=settings.ELEVENLABS_VOICE_ID)
    body = {
        "text": texto,
        "model_id": getattr(settings, "ELEVENLABS_MODEL", "eleven_multilingual_v2"),
        "voice_settings": {"stability": 0.45, "similarity_boost": 0.8, "style": 0.25, "use_speaker_boost": True},
    }
    try:
        resp = httpx.post(
            url, json=body, params={"output_format": "mp3_44100_128"},
            headers={"xi-api-key": settings.ELEVENLABS_API_KEY}, timeout=TIMEOUT_S,
        )
    except httpx.HTTPError as exc:
        raise VozError(f"no se pudo conectar con ElevenLabs: {exc}") from exc
    if resp.status_code != 200:
        raise VozError(f"ElevenLabs respondió {resp.status_code}: {resp.text[:300]}")
    try:
        return resp.json()
    except ValueError as exc:
        raise VozError("respuesta inválida de ElevenLabs") from exc


def palabras_de(alineacion: dict[str, Any]) -> list[dict[str, Any]]:
    """Palabras con el segundo en que empiezan, a partir de los tiempos por carácter."""
    chars = alineacion.get("characters") or []
    inicios = alineacion.get("character_start_times_seconds") or []
    out: list[dict[str, Any]] = []
    actual, desde = "", None
    for c, t in zip(chars, inicios):
        if c.isspace():
            if actual:
                out.append({"w": actual[:40], "t": round(float(desde), 2)})
            actual, desde = "", None
            continue
        if not actual:
            desde = t
        actual += c
    if actual:
        out.append({"w": actual[:40], "t": round(float(desde), 2)})
    return out


def _fin_de_cada_tramo(alineacion: dict[str, Any], largos: list[int]) -> list[float]:
    """Segundo en que termina de decirse cada tramo del texto (los tramos van unidos por un espacio)."""
    fines = alineacion.get("character_end_times_seconds") or []
    if not fines:
        raise VozError("ElevenLabs no devolvió los tiempos de la voz")
    out, pos = [], 0
    for largo in largos:
        pos += largo
        out.append(float(fines[min(pos, len(fines)) - 1]))
        pos += 1  # el espacio que une con el tramo siguiente
    return out


def duraciones(fines: list[float]) -> list[float]:
    """Duración de cada escena: corta un poco después de que termina su narración (la última deja una
    cola). Cada escena dura al menos `MIN_ESCENA_S` y como mucho `MAX_ESCENA_S`."""
    out: list[float] = []
    corte_previo = 0.0
    for i, fin in enumerate(fines):
        ultima = i == len(fines) - 1
        corte = fin + (COLA_S if ultima else PAUSA_ENTRE_ESCENAS_S)
        d = min(MAX_ESCENA_S, max(MIN_ESCENA_S, corte - corte_previo))
        out.append(round(d, 2))
        corte_previo += d
    return out


def _limpiar(texto: str) -> str:
    return re.sub(r"\s+", " ", texto.replace("*", "")).strip()


def locutar(guion: dict[str, Any], carpeta_pieza: Path, version: int) -> dict[str, Any]:
    """Devuelve el guion con voz (`audio` + duraciones nuevas). Lanza `VozError` o `BudgetExceeded`."""
    escenas = guion.get("escenas") or []
    tramos = [_limpiar(str(e.get("narracion") or "")) for e in escenas]
    if not all(tramos):
        raise VozError("hay escenas sin narración")
    texto = " ".join(tramos)
    estimado = estimar_usd(texto)
    if not costs.allow("elevenlabs", estimado):
        raise BudgetExceeded("sin presupuesto de voz (ElevenLabs) este mes")
    data = _pedir(texto)
    costs.track("elevenlabs", "marketing_voz", estimado, caracteres=len(texto))
    alineacion = data.get("alignment") or data.get("normalized_alignment") or {}
    audio = base64.b64decode(data.get("audio_base64") or "")
    if not audio:
        raise VozError("ElevenLabs no devolvió audio")
    archivo = f"voz-v{int(version)}.mp3"
    carpeta_pieza.mkdir(parents=True, exist_ok=True)
    (carpeta_pieza / archivo).write_bytes(audio)
    nuevas = duraciones(_fin_de_cada_tramo(alineacion, [len(t) for t in tramos]))
    con_voz = {**guion, "audio": {"archivo": archivo, "palabras": palabras_de(alineacion)[:600]}}
    con_voz["escenas"] = [{**e, "duracion_s": d} for e, d in zip(escenas, nuevas)]
    return con_voz


def sin_voz(guion: dict[str, Any]) -> dict[str, Any]:
    """Sin ElevenLabs: el reel sale mudo, con la narración (recortada) como subtítulo de cada escena."""
    escenas = []
    for e in guion.get("escenas") or []:
        e = dict(e)
        if not e.get("subtitulo") and e.get("narracion"):
            texto = _limpiar(e["narracion"])
            e["subtitulo"] = texto if len(texto) <= 70 else texto[:69].rsplit(" ", 1)[0] + "…"
        escenas.append(e)
    return {**guion, "escenas": escenas}
