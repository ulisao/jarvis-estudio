"""Edición automática de los videos donde Ulises sale hablando (2026-12).

Un video crudo del celular entra y sale:

1. **Cortes**: `ffmpeg silencedetect` encuentra los silencios largos (> `VIDEO_SILENCIO_MIN_S`) y se
   quitan, dejando un margen chico para que no corte palabras (jump cuts).
2. **Encuadre**: vertical 1080x1920. Si el video es más ancho que 9:16 se recorta al centro; si es
   más angosto se completa con el fondo de la marca (`ink` #09090c).
3. **Audio**: `loudnorm` (−14 LUFS, el nivel de Instagram).
4. **Subtítulos**: Whisper (faster-whisper, local, gratis; mismo modelo que whisper.cpp pero se instala
   con pip y anda en ARM) transcribe el video ya cortado; se agrupan de a 2–4 palabras y se queman con
   Instrument Sans en `bone` (#eeebe5) con borde fino `ink`, en el tercio inferior (DESIGN.md).
5. **Caption**: Haiku propone un caption con la transcripción (centavos; opcional).

Salida en `MEDIA_ROOT/video/<id>/`: `editado.mp4`, `subtitulos.srt`, `transcripcion.txt`.
Sin costo de API salvo el caption. Los modelos de Whisper se bajan una vez a `VIDEO_MODELOS_DIR`.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from django.conf import settings

log = logging.getLogger(__name__)

ANCHO, ALTO = 1080, 1920
FONDO = "0x09090c"
FUENTES_DIR = Path(__file__).resolve().parent / "fonts"
MARGEN_CORTE_S = 0.12  # se deja este margen a cada lado de un silencio que se corta
PALABRAS_POR_SUB = 3
CARACTERES_POR_SUB = 22


class VideoError(RuntimeError):
    pass


@dataclass
class Palabra:
    inicio: float
    fin: float
    texto: str


@dataclass
class ResultadoVideo:
    editado: Path
    srt: Path
    transcripcion: Path
    texto: str
    duracion_original: float
    duracion_final: float
    tramos: list[tuple[float, float]] = field(default_factory=list)


def _cfg(nombre: str, default: Any) -> Any:
    return getattr(settings, nombre, default)


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise VideoError("falta ffmpeg en la imagen (docker compose build)")
    return exe


def _correr(args: list[str], *, timeout: int = 1800) -> subprocess.CompletedProcess:
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        raise VideoError("ffmpeg tardó demasiado") from None
    if proc.returncode != 0:
        cola = (proc.stderr or "").strip().splitlines()[-3:]
        raise VideoError("ffmpeg falló: " + " | ".join(cola)[:400])
    return proc


def sondear(ruta: Path) -> dict[str, Any]:
    """Ancho, alto, duración, rotación y si tiene audio (ffprobe)."""
    exe = shutil.which("ffprobe")
    if not exe:
        raise VideoError("falta ffprobe en la imagen")
    proc = _correr([exe, "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(ruta)], timeout=120)
    data = json.loads(proc.stdout or "{}")
    video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    if not video:
        raise VideoError("el archivo no tiene video")
    ancho, alto = int(video.get("width") or 0), int(video.get("height") or 0)
    rot = 0
    for sd in video.get("side_data_list") or []:
        if "rotation" in sd:
            rot = int(float(sd["rotation"]))
    rot = int((video.get("tags") or {}).get("rotate") or rot)
    if abs(rot) % 180 == 90:  # el celular graba acostado con metadato de rotación
        ancho, alto = alto, ancho
    dur = float((data.get("format") or {}).get("duration") or video.get("duration") or 0)
    audio = any(s.get("codec_type") == "audio" for s in data.get("streams", []))
    return {"ancho": ancho, "alto": alto, "duracion": dur, "audio": audio}


def silencios(ruta: Path, *, umbral_db: int, minimo_s: float) -> list[tuple[float, float]]:
    """Tramos de silencio `(inicio, fin)` según `silencedetect`."""
    proc = _correr(
        [_ffmpeg(), "-hide_banner", "-nostats", "-i", str(ruta), "-af", f"silencedetect=noise={umbral_db}dB:d={minimo_s}", "-f", "null", "-"],
        timeout=900,
    )
    inicios = [float(m) for m in re.findall(r"silence_start: (-?[\d.]+)", proc.stderr)]
    fines = [float(m) for m in re.findall(r"silence_end: ([\d.]+)", proc.stderr)]
    return [(max(0.0, a), b) for a, b in zip(inicios, fines)]


def tramos_a_mantener(duracion: float, silencios_: list[tuple[float, float]], margen: float = MARGEN_CORTE_S) -> list[tuple[float, float]]:
    """Lo que queda del video al sacar los silencios (con `margen` de aire a cada lado)."""
    tramos: list[tuple[float, float]] = []
    cursor = 0.0
    for ini, fin in sorted(silencios_):
        # En los bordes del video no se deja aire: el silencio del principio o del final sale entero.
        corte_ini = 0.0 if ini <= 0.05 else ini + margen
        corte_fin = duracion if fin >= duracion - 0.05 else fin - margen
        if corte_fin - corte_ini <= 0.05:
            continue
        if corte_ini > cursor + 0.15:
            tramos.append((round(cursor, 3), round(corte_ini, 3)))
        cursor = max(cursor, corte_fin)
    if duracion - cursor > 0.15:
        tramos.append((round(cursor, 3), round(duracion, 3)))
    return tramos or [(0.0, round(duracion, 3))]


def _filtro_encuadre(ancho: int, alto: int) -> str:
    """Escala/recorta a 1080x1920: recorte al centro si sobra ancho, relleno `ink` si falta."""
    if ancho * ALTO > alto * ANCHO:  # más ancho que 9:16
        return f"scale=-2:{ALTO},crop={ANCHO}:{ALTO},setsar=1"
    return f"scale={ANCHO}:-2,pad={ANCHO}:{ALTO}:(ow-iw)/2:(oh-ih)/2:color={FONDO},setsar=1"


def cortar_y_encuadrar(origen: Path, destino: Path, info: dict[str, Any], tramos: list[tuple[float, float]]) -> None:
    """Corta los tramos, los une, encuadra a vertical y normaliza el audio (un solo ffmpeg)."""
    partes, etiquetas = [], []
    for i, (a, b) in enumerate(tramos):
        partes.append(f"[0:v]trim=start={a}:end={b},setpts=PTS-STARTPTS[v{i}]")
        if info["audio"]:
            partes.append(f"[0:a]atrim=start={a}:end={b},asetpts=PTS-STARTPTS[a{i}]")
            etiquetas.append(f"[v{i}][a{i}]")
        else:
            etiquetas.append(f"[v{i}]")
    n = len(tramos)
    if info["audio"]:
        partes.append(f"{''.join(etiquetas)}concat=n={n}:v=1:a=1[vc][ac]")
        partes.append("[ac]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[ao]")
    else:
        partes.append(f"{''.join(etiquetas)}concat=n={n}:v=1:a=0[vc]")
    partes.append(f"[vc]{_filtro_encuadre(info['ancho'], info['alto'])},fps=30,format=yuv420p[vo]")
    args = [_ffmpeg(), "-hide_banner", "-y", "-i", str(origen), "-filter_complex", ";".join(partes), "-map", "[vo]"]
    if info["audio"]:
        args += ["-map", "[ao]", "-c:a", "aac", "-b:a", "160k"]
    args += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-movflags", "+faststart", str(destino)]
    _correr(args)


def carpeta_modelos(configurada: Any, nombre: str) -> Path:
    """Carpeta escribible para modelos locales (Whisper, Piper). Primero la configurada; si no se
    puede crear (p. ej. `/app` montado desde el host con otro dueño), cae a `~/.cache/jarvis/<nombre>`
    y, en último caso, a la carpeta temporal. Antes el render del reel moría con PermissionError."""
    candidatas = [Path(configurada)] if configurada else []
    candidatas += [Path.home() / ".cache" / "jarvis" / nombre, Path(tempfile.gettempdir()) / "jarvis-modelos" / nombre]
    ultimo: OSError | None = None
    for i, d in enumerate(candidatas):
        try:
            d.mkdir(parents=True, exist_ok=True)
            if not os.access(d, os.W_OK):
                raise PermissionError(f"sin permiso de escritura en {d}")
        except OSError as exc:
            ultimo = exc
            continue
        if i and configurada:
            log.warning("modelos %s: no se puede usar %s (%s); uso %s", nombre, configurada, ultimo, d)
        return d
    raise VideoError(f"no hay carpeta escribible para los modelos de {nombre}: {ultimo}")


def transcribir(ruta: Path) -> list[Palabra]:
    """Palabras con tiempos (Whisper local). Vacío si el video no tiene voz."""
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise VideoError("falta faster-whisper en la imagen (docker compose build)") from exc
    modelos = carpeta_modelos(_cfg("VIDEO_MODELOS_DIR", None), "whisper")
    modelo = WhisperModel(str(_cfg("VIDEO_WHISPER_MODELO", "small")), device="cpu", compute_type="int8", download_root=str(modelos))
    segmentos, _ = modelo.transcribe(str(ruta), language="es", word_timestamps=True, vad_filter=True)
    palabras: list[Palabra] = []
    for seg in segmentos:
        for w in seg.words or []:
            texto = (w.word or "").strip()
            if texto:
                palabras.append(Palabra(float(w.start), float(w.end), texto))
    return palabras


def agrupar(palabras: list[Palabra], *, por_sub: int = PALABRAS_POR_SUB, max_chars: int = CARACTERES_POR_SUB) -> list[Palabra]:
    """Bloques cortos para subtítulos de reel (2–4 palabras): se corta también en puntuación."""
    bloques: list[Palabra] = []
    actual: list[Palabra] = []
    for p in palabras:
        texto = " ".join(x.texto for x in [*actual, p])
        if actual and (len(actual) >= por_sub or len(texto) > max_chars or p.inicio - actual[-1].fin > 0.6):
            bloques.append(Palabra(actual[0].inicio, actual[-1].fin, " ".join(x.texto for x in actual)))
            actual = []
        actual.append(p)
        if p.texto[-1:] in ".?!,;:":
            bloques.append(Palabra(actual[0].inicio, actual[-1].fin, " ".join(x.texto for x in actual)))
            actual = []
    if actual:
        bloques.append(Palabra(actual[0].inicio, actual[-1].fin, " ".join(x.texto for x in actual)))
    return bloques


def _ts(s: float, sep: str = ",") -> str:
    ms = int(round(s * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    seg, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{seg:02d}{sep}{ms:03d}"


def escribir_srt(bloques: list[Palabra], destino: Path) -> None:
    lineas = []
    for i, b in enumerate(bloques, 1):
        lineas += [str(i), f"{_ts(b.inicio)} --> {_ts(max(b.fin, b.inicio + 0.3))}", b.texto, ""]
    destino.write_text("\n".join(lineas), encoding="utf-8")


def escribir_ass(bloques: list[Palabra], destino: Path) -> None:
    """Subtítulos con el estilo de la marca: Instrument Sans, hueso con borde fino ink, tercio inferior."""
    cabecera = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        # Colores ASS en &HAABBGGRR: bone #eeebe5 -> &H00E5EBEE; ink #09090c -> &H000C0909
        "Style: Marca,Instrument Sans Medium,84,&H00E5EBEE,&H00E5EBEE,&H000C0909,&H00000000,0,0,0,0,100,100,-1,0,1,4,0,2,90,90,520,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    eventos = [
        f"Dialogue: 0,{_ts(b.inicio, '.')[1:-1]},{_ts(max(b.fin, b.inicio + 0.3), '.')[1:-1]},Marca,,0,0,0,,{b.texto.replace('{', '(').replace('}', ')')}"
        for b in bloques
    ]
    destino.write_text(cabecera + "\n".join(eventos) + "\n", encoding="utf-8")


def _quemar(video: Path, ass: Path, destino: Path, filtro: str) -> None:
    # ffmpeg corre dentro de la carpeta de trabajo: el filtro `subtitles` no se lleva bien con rutas raras.
    args = [_ffmpeg(), "-hide_banner", "-y", "-i", video.name, "-vf", filtro, "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "20", "-c:a", "copy", "-movflags", "+faststart", destino.name]
    try:
        proc = subprocess.run(args, cwd=video.parent, capture_output=True, text=True, timeout=1800, check=False)
    except subprocess.TimeoutExpired:
        raise VideoError("ffmpeg tardó demasiado quemando subtítulos") from None
    if proc.returncode != 0:
        raise VideoError("ffmpeg falló con los subtítulos: " + " | ".join((proc.stderr or "").strip().splitlines()[-3:])[:400])


def editar(origen: Path, carpeta: Path, *, subtitulos: bool = True) -> ResultadoVideo:
    """Edita `origen` y deja todo en `carpeta`. Lanza `VideoError` con un mensaje claro si algo falla."""
    carpeta.mkdir(parents=True, exist_ok=True)
    info = sondear(origen)
    if info["duracion"] <= 0:
        raise VideoError("no pude leer la duración del video")
    max_s = float(_cfg("VIDEO_MAX_S", 600))
    if info["duracion"] > max_s:
        raise VideoError(f"el video dura {info['duracion']:.0f} s y el máximo es {max_s:.0f} s")
    sil = silencios(origen, umbral_db=int(_cfg("VIDEO_SILENCIO_DB", -35)), minimo_s=float(_cfg("VIDEO_SILENCIO_MIN_S", 0.6))) if info["audio"] else []
    tramos = tramos_a_mantener(info["duracion"], sil)
    cortado = carpeta / "cortado.mp4"
    cortar_y_encuadrar(origen, cortado, info, tramos)
    final = carpeta / "editado.mp4"
    srt = carpeta / "subtitulos.srt"
    txt = carpeta / "transcripcion.txt"
    texto = ""
    if subtitulos and info["audio"]:
        palabras = transcribir(cortado)
        bloques = agrupar(palabras)
        texto = " ".join(p.texto for p in palabras)
        escribir_srt(bloques, srt)
        if bloques:
            ass = carpeta / "subtitulos.ass"
            escribir_ass(bloques, ass)
            _quemar(cortado, ass, final, f"subtitles=filename={ass.name}:fontsdir={FUENTES_DIR}")
            ass.unlink(missing_ok=True)
    if not final.exists():
        cortado.replace(final)
    cortado.unlink(missing_ok=True)
    if not srt.exists():
        srt.write_text("", encoding="utf-8")
    txt.write_text(texto, encoding="utf-8")
    dur_final = sum(b - a for a, b in tramos)
    return ResultadoVideo(final, srt, txt, texto, info["duracion"], round(dur_final, 2), tramos)
