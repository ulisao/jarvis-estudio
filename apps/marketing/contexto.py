"""Contexto que viaja al LLM: datos del estudio (a mano) y resúmenes de las piezas existentes."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from typing import Any

from django.conf import settings

from apps.estudio.models import PiezaContenido

CONTEXTO_JSON = Path(__file__).resolve().parent / "contexto_estudio.json"
PIEZAS_MAX = 80  # piezas existentes que viajan al modelo (las más recientes)

# 12.M3: grabación de pantalla cruda subida a una pieza (`MEDIA_ROOT/marketing/<pieza>/grabacion.<ext>`).
# El guion la nombra `grabacion.mp4|mov` (relativo a la pieza); el render la busca en la carpeta de la pieza.
GRABACION_EXTENSIONES = ("mp4", "mov")
GRABACION_MAX_BYTES = 60 * 1024 * 1024
GRABACION_MAX_S = 40
_GRABACION_RE = re.compile(r"^grabacion\.(mp4|mov)$")


def public_dir() -> Path:
    """`public/` del render: los assets permitidos son relativos a esta carpeta."""
    return Path(settings.BASE_DIR) / "apps" / "marketing" / "remotion" / "public"


@lru_cache(maxsize=1)
def _cargar() -> dict[str, Any]:
    return json.loads(CONTEXTO_JSON.read_text(encoding="utf-8"))


def contexto_estudio() -> dict[str, Any]:
    """Servicios, planes, trabajos reales y assets permitidos (`contexto_estudio.json`)."""
    return deepcopy(_cargar())


def piezas_existentes(excluir_id: int | None = None, cap: int = PIEZAS_MAX) -> list[dict[str, str]]:
    """Resumen `{idea, tema, formato}` de las `cap` piezas más recientes, sin la `excluir_id`."""
    qs = PiezaContenido.objects.all()  # desde 2026-12 los reels animados también cuentan (no repetir)
    if excluir_id is not None:
        qs = qs.exclude(pk=excluir_id)
    return [
        {"idea": idea, "tema": tema, "formato": formato}
        for idea, tema, formato in qs.order_by("-id").values_list("idea", "tema", "formato")[:cap]
    ]


def carpeta_pieza(pieza_id: int) -> Path:
    return Path(settings.MEDIA_ROOT) / "marketing" / str(int(pieza_id))


def grabacion(pieza: PiezaContenido) -> Path | None:
    """La grabación subida para esta pieza (si hay), con la extensión con que se subió."""
    for ext in GRABACION_EXTENSIONES:
        ruta = carpeta_pieza(pieza.pk) / f"grabacion.{ext}"
        if ruta.is_file():
            return ruta
    return None


def grabaciones_referidas(guion: dict[str, Any]) -> list[str]:
    """Nombres `grabacion.mp4|mov` que el guion usa en `imagen`/`video` de sus escenas."""
    nombres: list[str] = []
    for esc in guion.get("escenas") or []:
        if not isinstance(esc, dict):
            continue
        for campo in ("imagen", "video"):
            valor = esc.get(campo)
            if isinstance(valor, str) and _GRABACION_RE.match(valor) and valor not in nombres:
                nombres.append(valor)
    return nombres


def duracion_s(ruta: Path) -> float | None:
    """Duración en segundos con `ffprobe`; None si no está instalado o no pudo leerla.
    La imagen web no trae ffmpeg: entonces solo se valida tamaño y extensión."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    try:
        out = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(ruta)],
            capture_output=True, text=True, timeout=20, check=True,
        ).stdout.strip()
        return float(out)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def guardar_grabacion(pieza: PiezaContenido, archivo) -> Path:
    """Valida (extensión mp4/mov, ≤ 60 MB, ≤ 40 s si hay ffprobe) y guarda la grabación de la pieza,
    reemplazando la anterior. `ValueError` con el motivo si no se acepta (no se toca nada)."""
    nombre = Path(str(archivo.name)).name
    ext = nombre.rsplit(".", 1)[-1].lower() if "." in nombre else ""
    if ext not in GRABACION_EXTENSIONES:
        raise ValueError("La grabación tiene que ser un archivo mp4 o mov.")
    if archivo.size > GRABACION_MAX_BYTES:
        raise ValueError(f"La grabación pesa demasiado (máximo {GRABACION_MAX_BYTES // (1024 * 1024)} MB).")
    carpeta = carpeta_pieza(pieza.pk)
    carpeta.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=carpeta, suffix=f".{ext}", prefix=".subida-", delete=False) as tmp:
        for trozo in archivo.chunks():
            tmp.write(trozo)
        temporal = Path(tmp.name)
    try:
        largo = duracion_s(temporal)
        if largo is not None and largo > GRABACION_MAX_S:
            raise ValueError(f"La grabación dura {largo:.0f} s (máximo {GRABACION_MAX_S} s).")
        for otra in GRABACION_EXTENSIONES:
            (carpeta / f"grabacion.{otra}").unlink(missing_ok=True)
        destino = carpeta / f"grabacion.{ext}"
        temporal.replace(destino)
        return destino
    finally:
        temporal.unlink(missing_ok=True)


DESIGN_MD = Path(__file__).resolve().parent / "DESIGN.md"
# Secciones del DESIGN.md (sistema visual de estudiobaretta) que le sirven al guionista: la voz y las
# reglas de contenido de los posts. Los colores y tipografías los pone el render (Remotion).
SECCIONES_ESTILO = ("Overview", "Layout", "Voice & Content Strategy", "Do's and Don'ts")


@lru_cache(maxsize=1)
def estilo_marca() -> str:
    """Extracto del DESIGN.md (voz, grilla de los posts, qué sí y qué no) para el guion de cada pieza."""
    if not DESIGN_MD.is_file():
        return ""
    texto = DESIGN_MD.read_text(encoding="utf-8")
    partes = re.split(r"^## ", texto, flags=re.M)
    elegidas = [p for p in partes[1:] if p.split("\n", 1)[0].strip() in SECCIONES_ESTILO]
    return "\n\n".join("## " + p.strip() for p in elegidas)[:6000]


def contexto_guion(pieza: PiezaContenido) -> dict[str, Any]:
    ctx = contexto_estudio()
    estilo = estilo_marca()
    if estilo:
        ctx["estilo_marca"] = estilo
    subida = grabacion(pieza)
    if subida is not None:
        ctx["assets"] = [*ctx["assets"], subida.name]
    ctx["piezas_existentes"] = piezas_existentes(excluir_id=pieza.pk)
    try:
        from . import analisis

        referencias = analisis.referencias_de_estilo()
    except Exception:  # el radar nunca frena un guion
        referencias = {}
    if referencias:
        ctx["referencias_de_estilo"] = referencias
    return ctx
