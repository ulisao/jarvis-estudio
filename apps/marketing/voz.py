"""Voz de los reels automáticos (2026-12): gratis, sin suscripción.

Dos motores (`VOZ_MOTOR`):

- `piper` (por defecto): voz local en el servidor, acento argentino (`es_AR-daniela-high`). Gratis y
  sin cuentas; el modelo (~115 MB) se baja solo de Hugging Face la primera vez a `VOZ_MODELOS_DIR`.
- `google`: Google Cloud Text-to-Speech, voz Chirp 3 HD (más natural, español latino `es-US`). Gratis
  hasta 1 millón de caracteres por mes (un reel usa ~500). Necesita `GOOGLE_TTS_API_KEY` del proyecto
  de Google Cloud con la API activada.
- vacío: sin voz; el reel sale con la narración como subtítulo.

`locutar(guion, carpeta, version)` junta la `narracion` de las escenas en un solo texto, genera el audio
y saca el tiempo de cada palabra con Whisper local (el mismo de la edición de videos), así sirve para
cualquier motor:

- guarda `voz-v<version>.mp3` en la carpeta de la pieza (el render lo copia al bundle);
- arma `audio = {archivo, palabras: [{w, t}]}` para los subtítulos palabra por palabra (las palabras
  son las del guion, no lo que entendió Whisper: Whisper solo pone los tiempos);
- recalcula la `duracion_s` de cada escena para que dure lo que dura su narración.
"""

from __future__ import annotations

import base64
import logging
import re
import shutil
import subprocess
import tempfile
import unicodedata
import wave
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import httpx
from django.conf import settings

log = logging.getLogger(__name__)

COLA_S = 0.9  # silencio al final del reel (el cierre respira)
PAUSA_ENTRE_ESCENAS_S = 0.15
MIN_ESCENA_S = 1.5
MAX_ESCENA_S = 15.0
TIMEOUT_S = 120
SEG_POR_LETRA = 0.065  # para estimar cuando Whisper no reconoce una palabra

PIPER_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/es/{loc}/{nombre}/{calidad}/{modelo}.onnx"
GOOGLE_URL = "https://texttospeech.googleapis.com/v1/text:synthesize"


class VozError(RuntimeError):
    pass


def _cfg(nombre: str, defecto: Any) -> Any:
    return getattr(settings, nombre, defecto)


def motor() -> str:
    return str(_cfg("VOZ_MOTOR", "") or "").strip().lower()


def disponible() -> bool:
    m = motor()
    if m == "google":
        return bool(_cfg("GOOGLE_TTS_API_KEY", ""))
    if m == "piper":
        try:
            _piper()
        except ImportError:
            return False
        return True
    return False


# ---------------------------------------------------------------------------------- motores


def _piper():
    try:
        import piper_tts as mod  # piper >= 1.9
    except ImportError:  # pragma: no cover - versiones viejas
        import piper as mod
    return mod


def _modelos_dir() -> Path:
    d = Path(_cfg("VOZ_MODELOS_DIR", Path(settings.BASE_DIR) / ".cache" / "piper"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def _bajar(url: str, destino: Path) -> None:
    tmp = destino.with_suffix(destino.suffix + ".parcial")
    try:
        with httpx.stream("GET", url, follow_redirects=True, timeout=600) as resp:
            if resp.status_code != 200:
                raise VozError(f"no se pudo bajar la voz ({resp.status_code}): {url}")
            with tmp.open("wb") as f:
                for parte in resp.iter_bytes():
                    f.write(parte)
    except httpx.HTTPError as exc:
        raise VozError(f"no se pudo bajar la voz: {exc}") from exc
    tmp.replace(destino)


def modelo_piper() -> Path:
    """Ruta del modelo de Piper; lo baja la primera vez (`es_AR-daniela-high` → .onnx + .onnx.json)."""
    modelo = str(_cfg("VOZ_PIPER_MODELO", "es_AR-daniela-high"))
    onnx = _modelos_dir() / f"{modelo}.onnx"
    js = onnx.with_suffix(".onnx.json")
    if onnx.exists() and js.exists():
        return onnx
    try:
        loc, nombre, calidad = modelo.split("-", 2)
    except ValueError as exc:
        raise VozError(f"VOZ_PIPER_MODELO inválido: {modelo}") from exc
    url = PIPER_URL.format(loc=loc, nombre=nombre, calidad=calidad, modelo=modelo)
    log.info("bajando voz de Piper %s", modelo)
    _bajar(url + ".json", js)
    _bajar(url, onnx)
    return onnx


def _con_piper(texto: str, destino_wav: Path) -> None:
    mod = _piper()
    voz = mod.PiperVoice.load(str(modelo_piper()))
    conf = mod.SynthesisConfig(length_scale=float(_cfg("VOZ_PIPER_VELOCIDAD", 0.95)))
    with wave.open(str(destino_wav), "wb") as w:
        voz.synthesize_wav(texto, w, syn_config=conf)


def _con_google(texto: str, destino_mp3: Path) -> None:
    voz = str(_cfg("GOOGLE_TTS_VOZ", "es-US-Chirp3-HD-Charon"))
    body = {
        "input": {"text": texto},
        "voice": {"languageCode": "-".join(voz.split("-")[:2]), "name": voz},
        "audioConfig": {"audioEncoding": "MP3", "speakingRate": float(_cfg("GOOGLE_TTS_VELOCIDAD", 1.08))},
    }
    try:
        resp = httpx.post(GOOGLE_URL, params={"key": settings.GOOGLE_TTS_API_KEY}, json=body, timeout=TIMEOUT_S)
    except httpx.HTTPError as exc:
        raise VozError(f"no se pudo conectar con Google TTS: {exc}") from exc
    if resp.status_code != 200:
        raise VozError(f"Google TTS respondió {resp.status_code}: {resp.text[:300]}")
    try:
        audio = base64.b64decode(resp.json().get("audioContent") or "")
    except ValueError as exc:
        raise VozError("respuesta inválida de Google TTS") from exc
    if not audio:
        raise VozError("Google TTS no devolvió audio")
    destino_mp3.write_bytes(audio)


def _a_mp3(origen: Path, destino: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise VozError("falta ffmpeg en la imagen (docker compose build)")
    r = subprocess.run(
        [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(origen), "-ar", "44100", "-ac", "1",
         "-b:a", "128k", str(destino)],
        capture_output=True, text=True, timeout=120,
    )
    if r.returncode != 0:
        raise VozError(f"ffmpeg no pudo pasar la voz a mp3: {r.stderr[-300:]}")


def sintetizar(texto: str, destino_mp3: Path) -> None:
    """Genera el audio en `destino_mp3` con el motor configurado."""
    m = motor()
    if m == "google":
        _con_google(texto, destino_mp3)
    elif m == "piper":
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "voz.wav"
            _con_piper(texto, wav)
            _a_mp3(wav, destino_mp3)
    else:
        raise VozError("no hay motor de voz configurado (VOZ_MOTOR)")


# ---------------------------------------------------------------------------------- tiempos


@dataclass
class Tiempo:
    w: str
    inicio: float
    fin: float


def oir(ruta: Path) -> list[tuple[float, float, str]]:
    """Palabras que reconoce Whisper con sus tiempos (inicio, fin, texto)."""
    from apps.marketing import video

    try:
        return [(p.inicio, p.fin, p.texto) for p in video.transcribir(ruta)]
    except video.VideoError as exc:
        raise VozError(str(exc)) from exc


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]", "", s)


def alinear(palabras: list[str], oidas: list[tuple[float, float, str]]) -> list[Tiempo]:
    """Pone tiempos a las palabras del guion a partir de lo que oyó Whisper.

    Compara letra por letra (sin tildes ni signos), así un error de Whisper ("beserban" por "reservan")
    no corre los tiempos: cada palabra toma el tiempo de sus letras reconocidas, y las que no se
    reconocen se ubican entre sus vecinas."""
    if not oidas:
        raise VozError("Whisper no reconoció la voz")
    # Letras de Whisper con su tiempo (repartido dentro de cada palabra).
    letras_o: list[str] = []
    t_o: list[tuple[float, float]] = []
    for ini, fin, txt in oidas:
        n = _norm(txt)
        paso = (fin - ini) / max(1, len(n))
        for i, c in enumerate(n):
            letras_o.append(c)
            t_o.append((ini + paso * i, ini + paso * (i + 1)))
    # Letras del guion, con la palabra a la que pertenecen.
    letras_g: list[str] = []
    dueño: list[int] = []
    for k, w in enumerate(palabras):
        for c in _norm(w):
            letras_g.append(c)
            dueño.append(k)
    mapa: dict[int, int] = {}
    sm = SequenceMatcher(None, "".join(letras_g), "".join(letras_o), autojunk=False)
    for a, b, n in sm.get_matching_blocks():
        for i in range(n):
            mapa[a + i] = b + i
    inicios: list[float | None] = [None] * len(palabras)
    fines: list[float | None] = [None] * len(palabras)
    pos = 0
    for k, w in enumerate(palabras):
        n = len(_norm(w))
        idx = [i for i in range(pos, pos + n) if i in mapa]
        if idx:
            primera, ultima = idx[0], idx[-1]
            inicios[k] = max(0.0, t_o[mapa[primera]][0] - (primera - pos) * SEG_POR_LETRA)
            fines[k] = t_o[mapa[ultima]][1] + (pos + n - 1 - ultima) * SEG_POR_LETRA
        pos += n
    # Palabras sin letras reconocidas (o sin letras, como "—"): entre sus vecinas.
    total = oidas[-1][1]
    for k in range(len(palabras)):
        if inicios[k] is None:
            prev = next((fines[j] for j in range(k - 1, -1, -1) if fines[j] is not None), 0.0)
            sig = next((inicios[j] for j in range(k + 1, len(palabras)) if inicios[j] is not None), total)
            inicios[k] = prev
            fines[k] = max(prev, min(sig, prev + max(0.15, len(_norm(palabras[k])) * SEG_POR_LETRA)))
    out: list[Tiempo] = []
    ultimo = 0.0
    for w, ini, fin in zip(palabras, inicios, fines):
        ini = max(float(ini), ultimo)  # nunca para atrás
        fin = max(float(fin), ini)
        out.append(Tiempo(w, round(ini, 2), round(fin, 2)))
        ultimo = ini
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
    """Devuelve el guion con voz (`audio` + duraciones nuevas). Lanza `VozError`."""
    escenas = guion.get("escenas") or []
    tramos = [_limpiar(str(e.get("narracion") or "")) for e in escenas]
    if not all(tramos):
        raise VozError("hay escenas sin narración")
    texto = " ".join(tramos)
    archivo = f"voz-v{int(version)}.mp3"
    carpeta_pieza.mkdir(parents=True, exist_ok=True)
    destino = carpeta_pieza / archivo
    sintetizar(texto, destino)
    palabras_por_tramo = [t.split(" ") for t in tramos]
    todas = [w for ws in palabras_por_tramo for w in ws]
    tiempos = alinear(todas, oir(destino))
    fines, pos = [], 0
    for ws in palabras_por_tramo:
        pos += len(ws)
        fines.append(tiempos[pos - 1].fin)
    nuevas = duraciones(fines)
    palabras = [{"w": t.w[:40], "t": t.inicio} for t in tiempos][:600]
    con_voz = {**guion, "audio": {"archivo": archivo, "palabras": palabras}}
    con_voz["escenas"] = [{**e, "duracion_s": d} for e, d in zip(escenas, nuevas)]
    return con_voz


def sin_voz(guion: dict[str, Any]) -> dict[str, Any]:
    """Sin voz: el reel sale mudo, con la narración (recortada) como subtítulo de cada escena."""
    escenas = []
    for e in guion.get("escenas") or []:
        e = dict(e)
        if not e.get("subtitulo") and e.get("narracion"):
            texto = _limpiar(e["narracion"])
            e["subtitulo"] = texto if len(texto) <= 70 else texto[:69].rsplit(" ", 1)[0] + "…"
        escenas.append(e)
    return {**guion, "escenas": escenas}
