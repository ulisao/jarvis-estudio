"""Avisos en el panel (2026-12): lo que antes llegaba por Telegram, con sus botones.

Tocar un botón ejecuta el mismo handler que el botón de Telegram (`apps.bot.router`), pero con un
`PanelBot` que guarda las respuestas en el aviso en vez de mandarlas al chat.
"""

from __future__ import annotations

import logging
from pathlib import Path

from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.http import FileResponse, Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.bot.models import Aviso

from .views import render_panel

log = logging.getLogger(__name__)
POR_PAGINA = 60


class PanelBot:
    """Lo mínimo de `OwnerBot` que usan los handlers de callbacks, guardado en el aviso."""

    def __init__(self, aviso: Aviso) -> None:
        self.aviso = aviso
        self.mensajes: list[str] = []

    def send_message(self, text, buttons=None, *, silent=True, public_base_url=None):
        from apps.bot.notifier import _botones_json

        nuevo = Aviso.objects.create(texto=text, botones=_botones_json(buttons))
        self.mensajes.append(text)
        return {"message_id": nuevo.pk}

    def edit_message_text(self, message_id, text, buttons=None, *, plain=False):
        from apps.bot.notifier import _botones_json

        self.aviso.texto = text
        self.aviso.botones = _botones_json(buttons)
        self.aviso.save(update_fields=["texto", "botones"])
        return {"message_id": message_id}

    def answer_callback_query(self, callback_query_id, text=None):
        if text:
            self.mensajes.append(text)
        return True

    def send_media(self, group, *, silent=True):
        Aviso.objects.create(archivos=[{"path": i.path, "name": i.name, "kind": i.kind} for i in group])
        return [{"message_id": 0}]


def ejecutar_boton(aviso: Aviso, callback_data: str) -> str:
    """Corre el handler del botón como si se tocara en Telegram. Devuelve lo que contestó."""
    from apps.bot.router import Context, Incoming, router

    match = next(((p, h) for p, h in router.callbacks if callback_data.startswith(p)), None)
    if match is None:
        return "Ese botón ya no hace nada."
    gate = router.callback_gates.get(match[0])
    if gate is not None and not gate():
        return "Esa función está apagada."
    bot = PanelBot(aviso)
    incoming = Incoming(None, None, "callback", message_id=aviso.pk, text=aviso.texto,
                        callback_data=callback_data, callback_query_id="panel", chat_type="private")
    try:
        match[1](Context(incoming, bot))
    except Exception as exc:  # el panel no se cae por un handler roto
        log.exception("avisos: falló el botón %r", callback_data)
        return f"Falló: {exc}"
    return " · ".join(m for m in bot.mensajes if m) or "Listo."


@staff_member_required
def avisos(request):
    qs = Aviso.objects.all()
    sin_leer = qs.filter(leido__isnull=True).count()
    lista = list(qs[:POR_PAGINA])
    return render_panel(request, "panel/avisos.html", "avisos", avisos=lista, sin_leer=sin_leer)


@staff_member_required
@require_POST
def avisos_leidos(request):
    Aviso.objects.filter(leido__isnull=True).update(leido=timezone.now())
    return redirect("panel:avisos")


@staff_member_required
@require_POST
def aviso_boton(request, pk: int):
    aviso = get_object_or_404(Aviso, pk=pk)
    data = request.POST.get("data", "")
    validos = {b.get("callback_data") for fila in aviso.botones for b in fila}
    if not data or data not in validos:
        return HttpResponseBadRequest("Botón inválido")
    aviso.respuesta = ejecutar_boton(aviso, data)
    aviso.leido = aviso.leido or timezone.now()
    aviso.save(update_fields=["respuesta", "leido"])
    volver = request.POST.get("volver") or ""
    destino = volver if volver.startswith("/panel/") and "//" not in volver else "/panel/avisos/"
    return redirect(f"{destino}#aviso-{aviso.pk}")


@staff_member_required
def aviso_archivo(request, pk: int, n: int):
    """Un archivo adjunto del aviso (solo dentro de MEDIA_ROOT)."""
    aviso = get_object_or_404(Aviso, pk=pk)
    try:
        item = aviso.archivos[n]
    except (IndexError, TypeError):
        raise Http404
    raiz = Path(settings.MEDIA_ROOT).resolve()
    ruta = Path(item.get("path", "")).resolve()
    if not ruta.is_relative_to(raiz) or not ruta.is_file():
        raise Http404
    return FileResponse(ruta.open("rb"), filename=item.get("name") or ruta.name)
