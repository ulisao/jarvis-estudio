"""TikTok en el panel (2026-12): conectar la cuenta y ver qué se mandó a la bandeja de TikTok.

La lógica está en `apps.marketing.tiktok`. El login vuelve a `/panel/marketing/tiktok/volver/` en el
navegador de Ulises (TikTok no llama al servidor), así que no hace falta publicar nada nuevo en el túnel.
"""

from __future__ import annotations

import secrets

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

SESION_STATE = "tiktok_state"


def redirect_uri() -> str:
    fija = str(getattr(settings, "TIKTOK_REDIRECT_URI", "") or "")
    if fija:
        return fija
    base = str(getattr(settings, "PANEL_BASE_URL", "")).rstrip("/")
    return base + reverse("panel:tiktok_volver")


def tiktok_ctx() -> dict:
    from apps.marketing import tiktok
    from apps.marketing.models import EnvioTikTok

    return {
        "tt_configurado": tiktok.configurado(),
        "tt_cred": tiktok.credencial() if tiktok.configurado() else None,
        "tt_conectado": tiktok.conectado(),
        "tt_activo": tiktok.activo(),
        "tt_envios": list(EnvioTikTok.objects.exclude(estado=EnvioTikTok.Estado.DESCARTADO)
                          .select_related("publicacion__pieza")[:8]),
    }


def _volver_a_marketing():
    return redirect(reverse("panel:marketing") + "#tiktok")


@staff_member_required
@require_GET
def conectar(request):
    from apps.marketing import tiktok

    if not tiktok.configurado():
        messages.error(request, "Faltan TIKTOK_CLIENT_KEY y TIKTOK_CLIENT_SECRET en el .env.")
        return _volver_a_marketing()
    state = secrets.token_urlsafe(24)
    request.session[SESION_STATE] = state
    return redirect(tiktok.url_autorizar(redirect_uri(), state))


@staff_member_required
@require_GET
def volver(request):
    from apps.marketing import tiktok

    esperado = request.session.pop(SESION_STATE, None)
    if not esperado or not secrets.compare_digest(esperado, request.GET.get("state", "")):
        return HttpResponseBadRequest("El login de TikTok no coincide: probá conectar de nuevo.")
    if request.GET.get("error"):
        messages.error(request, f"TikTok no conectó: {request.GET.get('error_description') or request.GET['error']}")
        return _volver_a_marketing()
    code = request.GET.get("code", "")
    if not code:
        return HttpResponseBadRequest("TikTok no mandó el código")
    try:
        cred = tiktok.conectar(code, redirect_uri())
    except tiktok.TikTokError as exc:
        messages.error(request, str(exc))
        return _volver_a_marketing()
    messages.success(request, f"TikTok conectado{f' ({cred.nombre})' if cred.nombre else ''}.")
    return _volver_a_marketing()


@staff_member_required
@require_POST
def desconectar(request):
    from apps.marketing import tiktok

    tiktok.desconectar()
    messages.success(request, "TikTok desconectado: no se manda nada más.")
    return _volver_a_marketing()


@staff_member_required
@require_POST
def envio(request, pk: int):
    """Botones de un envío: reintentar o descartar."""
    from apps.marketing import tiktok
    from apps.marketing.models import EnvioTikTok

    obj = get_object_or_404(EnvioTikTok, pk=pk)
    accion = request.POST.get("accion", "")
    try:
        if accion == "reintentar":
            tiktok.reintentar(obj)
            messages.success(request, "Mandando de nuevo a TikTok…")
        elif accion == "descartar":
            tiktok.descartar(obj)
            messages.success(request, "Listo, no lo sigo.")
        else:
            return HttpResponseBadRequest("Acción inválida")
    except ValueError as exc:
        messages.error(request, str(exc))
    return _volver_a_marketing()
