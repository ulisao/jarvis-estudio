"""Archivos de las piezas aprobadas para que Instagram los baje (`/ig/m/<firma>`), sin login.

Solo sirve lo que `publicar.url_publica()` firmó (firma con vencimiento de 3 días) y solo archivos
de `MEDIA_ROOT/marketing/<pieza>/<version>/`. Las imágenes salen en JPEG (Instagram no acepta PNG):
la conversión se guarda al lado, en `ig/<nombre>.jpg`.
"""

from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.core import signing
from django.http import FileResponse, Http404
from django.views.decorators.http import require_GET

from . import publicar


def _carpeta() -> Path:
    return (Path(settings.MEDIA_ROOT) / "marketing").resolve()


def _jpeg(origen: Path) -> Path:
    destino = origen.parent / "ig" / (origen.stem + ".jpg")
    if destino.is_file() and destino.stat().st_mtime >= origen.stat().st_mtime:
        return destino
    from PIL import Image

    destino.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(origen) as im:
        fondo = Image.new("RGB", im.size, (9, 9, 12))  # transparencias sobre el negro de la marca
        im = im.convert("RGBA")
        fondo.paste(im, mask=im.getchannel("A"))
        fondo.save(destino, "JPEG", quality=92, optimize=True)
    return destino


@require_GET
def ig_media(request, firma: str):
    try:
        pieza, version, nombre = publicar.leer_firma(firma)
    except signing.BadSignature:
        raise Http404("Link vencido o inválido") from None
    if not nombre or "/" in nombre or "\\" in nombre or nombre in (".", ".."):
        raise Http404
    ruta = (_carpeta() / str(pieza) / str(version) / nombre).resolve()
    if not ruta.is_relative_to(_carpeta()) or not ruta.is_file():
        raise Http404
    sufijo = ruta.suffix.lower()
    if sufijo in (".png", ".jpg", ".jpeg"):
        ruta, tipo = (_jpeg(ruta) if sufijo == ".png" else ruta), "image/jpeg"
    elif sufijo in publicar.VIDEOS:
        tipo = "video/mp4" if sufijo == ".mp4" else "video/quicktime"
    else:
        raise Http404
    resp = FileResponse(open(ruta, "rb"), content_type=tipo)  # noqa: SIM115
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Cache-Control"] = "private, max-age=3600"
    return resp
