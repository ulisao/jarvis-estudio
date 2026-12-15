"""Voz de los reels automáticos (2026-12): gratis, sin suscripción.

Motores (`VOZ_MOTOR`):

- `auto` (por defecto): Gemini si hay `GEMINI_API_KEY`; si no hay o falla, Piper.
- `gemini`: Gemini TTS (capa gratis de Google AI Studio, sin tarjeta). La más expresiva: se le pide
  el tono ("locutor de reel, con energía") con `VOZ_ESTILO`.
- `piper`: voz local de hombre en el servidor (`es_MX-ald-medium`; la única argentina de Piper es de
  mujer). Gratis y sin cuentas, pero más plana; el modelo (~115 MB) se baja solo de Hugging Face la primera vez a `VOZ_MODELOS_DIR`.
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
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"


class VozError(RuntimeError):
    pass


def _cfg(nombre: str, defecto: Any) -> Any:
    return getattr(settings, nombre, defecto)


def motor() -> str:
    return str(_cfg("VOZ_MOTOR", "") or "").strip().lower()


def disponible() -> bool:
    m = motor()
    if m == "gemini":
        return bool(_cfg("GEMINI_API_KEY", ""))
    if m == "auto":
        return bool(_cfg("GEMINI_API_KEY", "")) or _hay_piper()
    if m == "google":
        return bool(_cfg("GOOGLE_TTS_API_KEY", ""))
    if m == "piper":
        return _hay_piper()
    return False


def _hay_piper() -> bool:
    try:
        _piper()
    except ImportError:
        return False
    return True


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
    """Ruta del modelo de Piper; lo baja la primera vez (`es_MX-ald-medium` → .onnx + .onnx.json)."""
    modelo = str(_cfg("VOZ_PIPER_MODELO", "es_MX-ald-medium"))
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
    conf = mod.SynthesisConfig(
        length_scale=float(_cfg("VOZ_PIPER_VELOCIDAD", 0.95)),
        noise_scale=0.8,  # un poco más de variación que el default (0,667): suena menos plana
        noise_w_scale=1.0,
    )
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


ESTILO = (
    "Leé el siguiente texto como un pibe argentino de unos 30 años que le cuenta algo a un amigo por "
    "un audio de WhatsApp: informal, cercano, con ganas y entusiasmo de verdad, sonriendo mientras habla. "
    "Acento rioplatense y voseo. Nada de locutor ni de tono publicitario o de vendedor: natural, como "
    "hablando, con ritmo ágil, subiendo el tono en las preguntas y con un poco de énfasis en los números. "
    "Leé solo el texto, sin agregar nada"
)


def _con_gemini(texto: str, destino_wav: Path) -> None:
    modelo = str(_cfg("GEMINI_TTS_MODELO", "gemini-3.1-flash-tts-preview"))
    body = {
        "contents": [{"parts": [{"text": f"{_cfg('VOZ_ESTILO', '') or ESTILO}:\n\n{texto}"}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": str(_cfg("GEMINI_TTS_VOZ", "Achird"))}}},
        },
    }
    try:
        resp = httpx.post(
            GEMINI_URL.format(modelo=modelo), json=body,
            headers={"x-goog-api-key": settings.GEMINI_API_KEY}, timeout=TIMEOUT_S,
        )
    except httpx.HTTPError as exc:
        raise VozError(f"no se pudo conectar con Gemini: {exc}") from exc
    if resp.status_code != 200:
        raise VozError(f"Gemini TTS respondió {resp.status_code}: {resp.text[:300]}")
    try:
        parte = resp.json()["candidates"][0]["content"]["parts"][0]["inlineData"]
        audio = base64.b64decode(parte["data"])
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise VozError("Gemini TTS no devolvió audio") from exc
    if not audio:
        raise VozError("Gemini TTS no devolvió audio")
    if audio[:4] == b"RIFF":
        destino_wav.write_bytes(audio)
        return
    # PCM crudo: 16 bits, mono, 24 kHz (o lo que diga el mimeType, ej. "audio/L16;codec=pcm;rate=24000").
    m = re.search(r"rate=(\d+)", str(parte.get("mimeType", "")))
    with wave.open(str(destino_wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(m.group(1)) if m else 24000)
        w.writeframes(audio)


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


def _por_wav(fn, texto: str, destino_mp3: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "voz.wav"
        fn(texto, wav)
        _a_mp3(wav, destino_mp3)


def _avisar_respaldo(exc: Exception) -> None:
    """Una vez por día: el reel salió con la voz local porque Gemini falló (así se ve el porqué)."""
    try:
        from . import pipeline

        if pipeline._primer_aviso_del_dia("voz_gemini"):
            pipeline._avisar(f"⚠️ La voz de Gemini falló y el reel salió con la voz local: {pipeline.esc(str(exc), 300)}")
    except Exception:  # el aviso nunca frena el reel
        log.exception("voz: no se pudo avisar el respaldo")


def sintetizar(texto: str, destino_mp3: Path) -> str:
    """Genera el audio en `destino_mp3` con el motor configurado. Devuelve el motor que se usó."""
    m = motor()
    if m == "google":
        _con_google(texto, destino_mp3)
    elif m == "gemini":
        _por_wav(_con_gemini, texto, destino_mp3)
    elif m == "piper":
        _por_wav(_con_piper, texto, destino_mp3)
    elif m == "auto":
        if _cfg("GEMINI_API_KEY", ""):
            try:
                _por_wav(_con_gemini, texto, destino_mp3)
                return "gemini"
            except VozError as exc:
                if not _hay_piper():
                    raise
                log.warning("voz: Gemini falló, sigo con Piper: %s", exc)
                _avisar_respaldo(exc)
        _por_wav(_con_piper, texto, destino_mp3)
        return "piper"
    else:
        raise VozError("no hay motor de voz configurado (VOZ_MOTOR)")
    return m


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


# --------------------------------------------------------------------- ¿hacen falta subtítulos?

# Campos de una escena que no son texto en pantalla.
_NO_PANTALLA = {"componente", "narracion", "subtitulo", "duracion_s", "transicion", "efecto", "icono",
                "variante", "layout", "color", "acento", "tono", "sticker", "archivo", "imagen", "url_imagen", "concepto"}
_VACIAS = set("""para pero porque como cuando donde esto esta este estos estas eso esos esas
aquello todo toda todos todas cada otro otra otros otras mismo misma muy mucho mucha muchos muchas
poco poca algo nada sobre entre desde hasta hacia tiene tienen tenes tenés hace hacen haces hacés
puede pueden podes podés estan están estas estás sino solo sólo tambien también ahora despues después
entonces cual cuál cuales quien quién vos ustedes ellos ellas nosotros tuyo tuya suyo suya nuestro
nuestra""".split())
_NUMEROS = set("""uno una dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince
dieciseis diecisiete dieciocho diecinueve veinte veinti veintiuno veintidos veintitres veinticuatro
veinticinco treinta cuarenta cincuenta sesenta setenta ochenta noventa cien ciento cientos doscientos
trescientos cuatrocientos quinientos seiscientos setecientos ochocientos novecientos mil miles millon
millones medio media doble triple mitad porciento""".split())
_MONEDA = {"pesos", "peso", "dolares", "dolar", "lucas", "luca"}


def _palabras_norm(texto: str) -> list[str]:
    return [w for w in (_norm(x) for x in re.split(r"[\s/\-–—]+", texto)) if w]


def texto_en_pantalla(escena: dict[str, Any]) -> str:
    """Todo el texto que se ve en una escena (títulos, filas, mensajes...), sin la narración."""
    partes: list[str] = []

    def juntar(v: Any, clave: str = "") -> None:
        if clave in _NO_PANTALLA:
            return
        if isinstance(v, str):
            partes.append(v.replace("*", ""))
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            partes.append(str(v))
        elif isinstance(v, dict):
            for k, x in v.items():
                juntar(x, k)
        elif isinstance(v, list):
            for x in v:
                juntar(x, clave)

    juntar(escena)
    return " ".join(partes)


def cobertura(narracion: str, pantalla: str) -> float:
    """Qué parte de lo que dice la voz (palabras con contenido) ya está escrito en pantalla, de 0 a 1.
    Los números dichos en palabras cuentan si en pantalla hay cifras; "pesos" cuenta si hay "$"."""
    vistas = set(_palabras_norm(pantalla))
    hay_cifras = any(c.isdigit() for c in pantalla)
    hay_moneda = "$" in pantalla or "usd" in vistas
    raices = {w[:5] for w in vistas if len(w) >= 5}
    claves = [w for w in _palabras_norm(narracion) if len(w) >= 4 and w not in _VACIAS]
    claves += [w for w in _palabras_norm(narracion) if w in _NUMEROS and len(w) < 4]  # "dos", "mil"
    if not claves:
        return 1.0
    dichas = 0
    for w in claves:
        if w in vistas or (len(w) >= 5 and w[:5] in raices):
            dichas += 1
        elif w in _NUMEROS or w.isdigit():
            dichas += hay_cifras
        elif w in _MONEDA:
            dichas += hay_moneda
    return dichas / len(claves)


def escenas_sin_subtitulos(guion: dict[str, Any]) -> list[int]:
    """Escenas donde el texto en pantalla ya cuenta lo que dice la voz: ahí los subtítulos sobran."""
    umbral = float(_cfg("VOZ_UMBRAL_SIN_SUBTITULOS", 0.7))
    out = []
    for i, e in enumerate(guion.get("escenas") or []):
        narr = _limpiar(str(e.get("narracion") or ""))
        if narr and cobertura(narr, texto_en_pantalla(e)) >= umbral:
            out.append(i)
    return out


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
    audio: dict[str, Any] = {"archivo": archivo, "palabras": palabras}
    sobran = escenas_sin_subtitulos(guion)
    if sobran:
        audio["sin_subtitulos"] = sobran
    con_voz = {**guion, "audio": audio}
    con_voz["escenas"] = [{**e, "duracion_s": d} for e, d in zip(escenas, nuevas)]
    return con_voz


def sin_voz(guion: dict[str, Any]) -> dict[str, Any]:
    """Sin voz: el reel sale mudo, con la narración (recortada) como subtítulo de cada escena, salvo
    donde el texto en pantalla ya dice lo mismo."""
    escenas = []
    sobran = set(escenas_sin_subtitulos(guion))
    for i, e in enumerate(guion.get("escenas") or []):
        e = dict(e)
        if not e.get("subtitulo") and e.get("narracion") and i not in sobran:
            texto = _limpiar(e["narracion"])
            e["subtitulo"] = texto if len(texto) <= 70 else texto[:69].rsplit(" ", 1)[0] + "…"
        escenas.append(e)
    return {**guion, "escenas": escenas}
