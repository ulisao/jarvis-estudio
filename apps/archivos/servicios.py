"""Alta, rutas seguras y limpieza de adjuntos. Único lugar que crea Adjuntos (panel e importador)."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.core.files.storage import default_storage
from django.db.models import Max

from .models import Adjunto

# clave corta (URL) -> (app_label, model_name). Whitelist de padres posibles.
MODELOS = {
    "pieza": ("estudio", "piezacontenido"),
    "proyecto": ("estudio", "proyecto"),
    "consulta": ("consultas", "consulta"),
}

TIPOS_POR_EXT = {
    "png": "imagen", "jpg": "imagen", "jpeg": "imagen", "webp": "imagen", "gif": "imagen",
    "mp4": "video", "mov": "video", "pdf": "documento",
    "txt": "texto", "md": "texto", "srt": "texto", "zip": "otro",
}
CARPETA = "adjuntos"


class ArchivoInvalido(ValueError):
    """Extensión no permitida, archivo demasiado grande u objeto padre no permitido."""


def clave_de(objeto) -> str:
    meta = objeto._meta
    for clave, (app_label, modelo) in MODELOS.items():
        if (meta.app_label, meta.model_name) == (app_label, modelo):
            return clave
    raise ArchivoInvalido(f"No se pueden adjuntar archivos a {meta.label}.")


def modelo_de(clave: str):
    if clave not in MODELOS:
        return None
    return apps.get_model(*MODELOS[clave])


def adjuntos_de(objeto):
    return Adjunto.objects.filter(content_type=ContentType.objects.get_for_model(objeto), object_id=objeto.pk)


def sanear(nombre: str) -> str:
    base = Path(nombre.replace("\\", "/")).name
    stem, _, ext = base.rpartition(".")
    if not stem:
        stem, ext = ext, ""
    ascii_ = unicodedata.normalize("NFKD", stem).encode("ascii", "ignore").decode()
    stem = re.sub(r"[^a-z0-9_]+", "-", ascii_.lower()).strip("-") or "archivo"
    return f"{stem}.{ext.lower()}" if ext else stem


def ruta_destino(instance, filename: str) -> str:
    """`adjuntos/<modelo>/<id>/<nombre-saneado>`; si existe, sufijo -2, -3… (determinista)."""
    carpeta = f"{CARPETA}/{instance.content_type.model}/{instance.object_id}"
    nombre = sanear(filename)
    stem, punto, ext = nombre.rpartition(".")
    if not punto:
        stem, ext = nombre, ""
    candidato, n = f"{carpeta}/{nombre}", 1
    while default_storage.exists(candidato):
        n += 1
        candidato = f"{carpeta}/{stem}-{n}" + (f".{ext}" if ext else "")
    return candidato


def max_bytes() -> int:
    return int(settings.ADJUNTOS_MAX_MB) * 1024 * 1024


def validar(nombre: str, tamano: int) -> str:
    """Devuelve el tipo o levanta ArchivoInvalido."""
    ext = nombre.rpartition(".")[2].lower() if "." in nombre else ""
    if ext not in TIPOS_POR_EXT:
        raise ArchivoInvalido(
            f"{nombre}: extensión no permitida (.{ext or '?'}). Permitidas: {', '.join(sorted(TIPOS_POR_EXT))}.")
    if tamano > max_bytes():
        raise ArchivoInvalido(f"{nombre} pesa más de {settings.ADJUNTOS_MAX_MB} MB.")
    return TIPOS_POR_EXT[ext]


def crear_adjunto(objeto, archivo, nombre: str | None = None, nota: str = "") -> Adjunto:
    """Adjunta `archivo` (objeto tipo File con `.size`) a `objeto`. Valida antes de escribir."""
    clave_de(objeto)
    nombre = Path((nombre or archivo.name).replace("\\", "/")).name
    tipo = validar(nombre, archivo.size)
    ct = ContentType.objects.get_for_model(objeto)
    ultimo = Adjunto.objects.filter(content_type=ct, object_id=objeto.pk).aggregate(m=Max("orden"))["m"] or 0
    adjunto = Adjunto(content_type=ct, object_id=objeto.pk, nombre=nombre, tipo=tipo,
                      tamano=archivo.size, orden=ultimo + 1, nota=nota)
    adjunto.archivo.save(nombre, archivo, save=False)
    adjunto.save()
    return adjunto


def _base() -> Path:
    return (Path(settings.MEDIA_ROOT) / CARPETA).resolve()


def _resolver(nombre: str) -> Path | None:
    if not nombre or "\x00" in nombre:
        return None
    ruta = (Path(settings.MEDIA_ROOT) / nombre).resolve()
    return ruta if ruta.is_relative_to(_base()) and ruta != _base() else None


def ruta_segura(adjunto: Adjunto) -> Path | None:
    """Ruta del archivo si es un archivo común dentro de MEDIA_ROOT/adjuntos; si no, None."""
    ruta = _resolver(adjunto.archivo.name)
    return ruta if ruta is not None and ruta.is_file() else None


def borrar_archivo(nombre: str) -> None:
    """Borra el archivo (solo si está dentro de MEDIA_ROOT/adjuntos) y las carpetas vacías."""
    ruta = _resolver(nombre)
    if ruta is None:
        return
    try:
        if ruta.is_file():
            ruta.unlink()
        carpeta = ruta.parent
        while carpeta != _base() and carpeta.is_relative_to(_base()):
            carpeta.rmdir()
            carpeta = carpeta.parent
    except OSError:
        pass
