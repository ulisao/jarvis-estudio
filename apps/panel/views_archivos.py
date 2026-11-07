"""Archivos adjuntos de piezas, proyectos y consultas (S2). Solo staff; nunca por MEDIA_URL."""

from __future__ import annotations

import mimetypes
import tempfile
import zipfile

from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt, csrf_protect
from django.views.decorators.http import require_POST

from apps.archivos import servicios
from apps.archivos.models import Adjunto
from apps.archivos.upload import TopeArchivoHandler
from apps.estudio.models import PiezaContenido

from . import crud

PREVIEW_MAX_BYTES = 200 * 1024
PREVIEW_CHARS = 3000
ZIP_RAM_BYTES = 8 * 1024 * 1024
FICHA = {"pieza": "panel:pieza_detalle", "proyecto": "panel:proyecto_detalle", "consulta": "panel:consulta_detalle"}
# Tipos que el navegador puede mostrar en línea sin riesgo; el resto siempre se descarga.
INLINE = {"imagen", "video", "documento", "texto"}


def _preview(adjunto: Adjunto) -> str:
    if adjunto.tipo != "texto" or adjunto.tamano > PREVIEW_MAX_BYTES:
        return ""
    ruta = servicios.ruta_segura(adjunto)
    if ruta is None:
        return ""
    return ruta.read_text(encoding="utf-8", errors="replace")[:PREVIEW_CHARS]


def contexto_archivos(objeto, *, errores: list[str] | None = None, subidos: int = 0) -> dict:
    """Contexto del parcial `panel/partials/archivos.html` para cualquier objeto adjuntable."""
    clave = servicios.clave_de(objeto)
    items = [{"a": a, "preview": _preview(a)} for a in servicios.adjuntos_de(objeto)]
    return {"archivos": {"clave": clave, "objeto": objeto, "items": items, "errores": errores or [],
                         "subidos": subidos, "max_mb": settings.ADJUNTOS_MAX_MB}}


def _padre(clave: str, pk: int):
    modelo = servicios.modelo_de(clave)
    if modelo is None:
        raise Http404("Modelo no adjuntable")
    return get_object_or_404(modelo, pk=pk)


def _bloque(request, objeto, *, status: int = 200, **kw):
    if crud.es_htmx(request):
        return render(request, "panel/partials/archivos.html", contexto_archivos(objeto, **kw), status=status)
    return redirect(reverse(FICHA[servicios.clave_de(objeto)], args=[objeto.pk]))


@csrf_exempt
@require_POST
def archivos_subir(request, modelo: str, pk: int):
    """Pone el handler de tope ANTES de que algo lea POST/FILES; recién después aplica CSRF y staff."""
    request.upload_handlers.insert(0, TopeArchivoHandler(request))
    return _archivos_subir(request, modelo, pk)


@csrf_protect
@staff_member_required
def _archivos_subir(request, modelo: str, pk: int):
    objeto = _padre(modelo, pk)
    errores, subidos = [], 0
    archivos = request.FILES.getlist("archivos")  # parsea el multipart (y llena los excedidos)
    excedidos = next((h.excedidos for h in request.upload_handlers if isinstance(h, TopeArchivoHandler)), [])
    errores = [f"{nombre} pesa más de {settings.ADJUNTOS_MAX_MB} MB." for nombre in excedidos]
    for f in archivos:
        try:
            servicios.crear_adjunto(objeto, f)
            subidos += 1
        except servicios.ArchivoInvalido as exc:
            errores.append(str(exc))
    return _bloque(request, objeto, errores=errores, subidos=subidos, status=413 if excedidos else 200)


def _respuesta(adjunto: Adjunto, *, descargar: bool):
    ruta = servicios.ruta_segura(adjunto)
    if ruta is None:
        raise Http404("Archivo no encontrado")
    en_linea = not descargar and adjunto.tipo in INLINE
    tipo = mimetypes.guess_type(adjunto.nombre)[0] or "application/octet-stream"
    if adjunto.nombre.lower().endswith(("md", "srt")):
        tipo = "text/plain; charset=utf-8"
    r = FileResponse(open(ruta, "rb"), as_attachment=not en_linea, filename=adjunto.nombre,  # noqa: SIM115
                     content_type=tipo)
    r["X-Content-Type-Options"] = "nosniff"
    r["Cache-Control"] = "private, max-age=300"
    return r


@staff_member_required
def archivo_ver(request, pk: int):
    return _respuesta(get_object_or_404(Adjunto, pk=pk), descargar=False)


@staff_member_required
def archivo_descargar(request, pk: int):
    return _respuesta(get_object_or_404(Adjunto, pk=pk), descargar=True)


@staff_member_required
@require_POST
def archivo_borrar(request, pk: int):
    adjunto = get_object_or_404(Adjunto, pk=pk)
    objeto = adjunto.objeto
    adjunto.delete()
    if objeto is None:
        return redirect("panel:inicio")
    return _bloque(request, objeto)


@staff_member_required
def archivos_zip(request, modelo: str, pk: int):
    objeto = _padre(modelo, pk)
    pares = [(a, servicios.ruta_segura(a)) for a in servicios.adjuntos_de(objeto)]
    pares = [(a, r) for a, r in pares if r is not None]
    if not pares:
        raise Http404("Sin archivos")
    # En RAM hasta 8 MB; por encima se vuelca a disco. FileResponse lo cierra al terminar.
    tmp = tempfile.SpooledTemporaryFile(max_size=ZIP_RAM_BYTES)  # noqa: SIM115
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
        for i, (a, ruta) in enumerate(pares, 1):
            z.write(ruta, arcname=f"{i:02d}_{servicios.sanear(a.nombre)}")
    tmp.seek(0)
    return FileResponse(tmp, as_attachment=True, filename=f"{modelo}-{pk}.zip", content_type="application/zip")


@staff_member_required
@require_POST
def pieza_caption(request, pk: int):
    pieza = get_object_or_404(PiezaContenido, pk=pk)
    pieza.caption = request.POST.get("caption", "").strip("\r\n")
    pieza.save(update_fields=["caption"])
    return redirect("panel:pieza_detalle", pk=pk)
