"""Leads en el panel (11.P2): tablero por estado, tabla filtrable, ficha y acciones HTMX.

La ficha muestra el Instagram del lead (leads-ig): estado, foto de perfil, bio, web del perfil y
la grilla de las 6 fotos más nuevas. Las fotos se sirven con `lead_instagram_foto` (solo staff y
solo las que figuran en `Lead.instagram_perfil`): `MEDIA_ROOT` no se publica.
"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import FileResponse, Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from apps.leads import aprender, brief, consejo, demos, resultados
from apps.leads.instagram_photos import DjangoInstagramPhotoStore
from apps.leads.models import Interaction, Lead, ReglaLead
from core.contracts import types as ct

from .views import render_panel

STATUS = [s.value for s in ct.LeadStatus]
STATUS_LABELS = {s: s.replace("_", " ").capitalize() for s in STATUS}
SERVICIOS = [(s.value, s.value.replace("_", " ").capitalize()) for s in ct.ServiceKind]
POR_COLUMNA = 30


def _int(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _filtrar(request):
    qs = Lead.objects.all()
    f = {k: (request.GET.get(k) or "").strip() for k in ("q", "rubro", "servicio", "status", "score_min", "score_max")}
    if f["q"]:
        qs = qs.filter(nombre__icontains=f["q"])
    if f["rubro"]:
        qs = qs.filter(rubro=f["rubro"])
    if f["servicio"] in dict(SERVICIOS):
        qs = qs.filter(servicio_sugerido=f["servicio"])
    if f["status"] in STATUS:
        qs = qs.filter(status=f["status"])
    if (lo := _int(f["score_min"])) is not None:
        qs = qs.filter(score__gte=lo)
    if (hi := _int(f["score_max"])) is not None:
        qs = qs.filter(score__lte=hi)
    return qs, f


@staff_member_required
def leads(request):
    vista = request.GET.get("vista")
    if vista not in ("tabla", "demos", "ruta", "vender", "aprendizaje"):
        vista = "tablero"
    qs, filtros = _filtrar(request)
    ctx = {
        "vista": vista,
        "filtros": filtros,
        "rubros": sorted(Lead.objects.exclude(rubro="").order_by().values_list("rubro", flat=True).distinct()),
        "servicios": SERVICIOS,
        "estados": [(s, STATUS_LABELS[s]) for s in STATUS],
    }
    if vista == "demos":
        ctx.update(demos_ctx())
    elif vista == "ruta":
        ctx.update(ruta_ctx(request.GET.get("localidad", "")))
    elif vista == "vender":
        pass  # manual de bolsillo: texto fijo (partials/leads_manual.html)
    elif vista == "aprendizaje":
        ctx["aprendido"] = aprendizaje_ctx()
    elif vista == "tabla":
        ctx["leads"] = list(qs[:300])
    else:
        columnas = []
        for s in STATUS:
            col = qs.filter(status=s)
            columnas.append(
                {"status": s, "label": STATUS_LABELS[s], "total": col.count(), "leads": list(col[:POR_COLUMNA])}
            )
        ctx["columnas"] = columnas
    return render_panel(request, "panel/leads.html", "leads", **ctx)


IG_FUENTES = {
    "web": "la web del comercio",
    "maps": "su ficha de Google Maps",
    "google": "Google",
    "manual": "cargado a mano",
}
_IG_FOTO = re.compile(r"^\d{2}\.(?:jpg|png|webp)$")
_IG_TIPOS = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


def _web_segura(url: str) -> str:
    try:
        return url if urlsplit(url).scheme.lower() in ("http", "https") else ""
    except ValueError:
        return ""


def _instagram_ctx(lead: Lead) -> dict:
    """Lo que muestra la tarjeta de Instagram (todo sale de `Lead.instagram_perfil`)."""
    perfil = lead.instagram_perfil or {}
    estado = lead.instagram_estado or ""
    ctx = {
        "estado": estado or "pendiente",
        "estado_label": Lead.IGEstado(estado).label if estado in Lead.IGEstado.values else estado,
        "usuario": lead.instagram,
        "url": f"https://www.instagram.com/{lead.instagram}/" if lead.instagram else "",
        "nombre": perfil.get("nombre") or "",
        "bio": perfil.get("bio") or "",
        "web": _web_segura(str(perfil.get("web") or "")),
        "categoria": perfil.get("categoria") or "",
        "seguidores": perfil.get("seguidores"),
        "privada": bool(perfil.get("privada")),
        "foto": reverse("panel:lead_instagram_foto", args=[lead.pk, "perfil"]) if perfil.get("foto_perfil") else "",
        "posts": [
            reverse("panel:lead_instagram_foto", args=[lead.pk, str(p).rsplit("/", 1)[-1]])
            for p in perfil.get("posts") or []
        ],
        "motivo": perfil.get("motivo") or "",
        "descartados": [
            f"@{d.get('usuario')}" + (f" ({d['puntos']})" if d.get("puntos") is not None else f" ({d.get('motivo', '')})")
            for d in perfil.get("descartados") or [] if d.get("usuario")
        ],
    }
    fuente = IG_FUENTES.get(perfil.get("fuente") or "", "")
    if lead.instagram and fuente:
        detalle = f"Encontrado por {fuente}"
        if perfil.get("puntos") is not None:
            detalle += f" · {perfil['puntos']} puntos ({', '.join(perfil.get('senales') or [])})"
        ctx["detalle"] = detalle
    if estado == Lead.IGEstado.DUDOSO:
        ctx["ayuda"] = f"¿No es el suyo? Por Telegram: /ig {lead.pk} @usuario lo corrige."
    elif estado == Lead.IGEstado.NO_ENCONTRADO:
        ctx["ayuda"] = f"Si lo conocés, por Telegram: /ig {lead.pk} @usuario."
    elif not estado:
        ctx["ayuda"] = f"Todavía no se buscó. Por Telegram: /ig {lead.pk} lo busca."
    return ctx


def _plan(lead: Lead) -> dict:
    d = lead.dossier or {}
    return {} if d.get("error") else (d.get("abordaje") or {})


def _ficha_ctx(lead: Lead) -> dict:
    return {
        "lead": lead,
        "plan": _plan(lead),
        "plan_preparando": demos.preparando(lead),
        "interacciones": list(lead.interactions.order_by("-created_at", "-id")),
        "estados": [(s, STATUS_LABELS[s]) for s in STATUS],
        "estado_label": STATUS_LABELS.get(lead.status, lead.status),
        "web_check": lead.web_check or {},
        "ig": _instagram_ctx(lead),
        "resultados": [(k, v["label"]) for k, v in resultados.RESULTADOS.items()],
        "motivos_no": resultados.MOTIVOS_NO,
        "motivos_descarte": aprender.MOTIVOS_DESCARTE,
        "resultado_label": resultados.RESULTADOS.get(lead.resultado, {}).get("label", ""),
        "consejo": consejo.ultimo(lead),
        "brief": brief.brief(lead),
        "brief_pedido": brief.PEDIDOS[brief.necesidad(lead)][0],
        "brief_fotos": len(brief.fotos(lead)),
    }


@staff_member_required
@require_GET
def lead_instagram_foto(request, pk: int, archivo: str):
    """Una foto guardada del Instagram del lead: `perfil` o `NN.<ext>` de la grilla. Solo las que
    figuran en su `instagram_perfil` y solo dentro de `MEDIA_ROOT/instagram/`."""
    lead = get_object_or_404(Lead, pk=pk)
    perfil = lead.instagram_perfil or {}
    if archivo == "perfil":
        relativa = str(perfil.get("foto_perfil") or "")
    elif _IG_FOTO.match(archivo):
        relativa = next((str(p) for p in perfil.get("posts") or [] if str(p).rsplit("/", 1)[-1] == archivo), "")
    else:
        relativa = ""
    if not relativa:
        raise Http404("Sin esa foto")
    raiz = Path(DjangoInstagramPhotoStore().root)
    ruta = (raiz / relativa).resolve()
    if (raiz / "instagram").resolve() not in ruta.parents or ruta.suffix.lower() not in _IG_TIPOS or not ruta.is_file():
        raise Http404("Sin esa foto")
    respuesta = FileResponse(ruta.open("rb"), content_type=_IG_TIPOS[ruta.suffix.lower()])
    respuesta["Cache-Control"] = "private, max-age=86400"
    return respuesta


@staff_member_required
def lead_detalle(request, pk: int):
    lead = get_object_or_404(Lead, pk=pk)
    return render_panel(request, "panel/lead_detalle.html", "leads", **_ficha_ctx(lead))


@staff_member_required
@require_GET
def lead_brief(request, pk: int):
    """El brief del lead como .md, para guardarlo o arrastrarlo a Claude."""
    lead = get_object_or_404(Lead, pk=pk)
    response = HttpResponse(brief.brief(lead), content_type="text/markdown; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{brief.nombre_archivo(lead, "md")}"'
    return response


@staff_member_required
@require_GET
def lead_brief_fotos(request, pk: int):
    """Las fotos de su Instagram en un zip, para pasárselas a Claude junto con el brief."""
    lead = get_object_or_404(Lead, pk=pk)
    data = brief.fotos_zip(lead)
    if data is None:
        raise Http404("sin fotos")
    response = HttpResponse(data, content_type="application/zip")
    response["Content-Disposition"] = f'attachment; filename="{brief.nombre_archivo(lead, "zip")}"'
    return response


def _responder_ficha(request, lead: Lead, **extra):
    """HTMX: devuelve solo el bloque de la ficha; sin HTMX, el detalle completo."""
    ctx = {**_ficha_ctx(lead), **extra}
    if request.headers.get("HX-Request"):
        return render(request, "panel/partials/lead_ficha.html", ctx)
    return render_panel(request, "panel/lead_detalle.html", "leads", **ctx)


def _cambiar_estado(lead: Lead, nuevo: str) -> None:
    anterior = lead.status
    if anterior == nuevo:
        return
    lead.status = nuevo
    lead.save(update_fields=["status", "updated_at"])
    Interaction.objects.create(
        lead=lead, kind=ct.InteractionKind.ESTADO.value,
        text=f"{STATUS_LABELS.get(anterior, anterior)} → {STATUS_LABELS[nuevo]}",
        extra={"origen": "panel", "de": anterior, "a": nuevo},
    )


@staff_member_required
@require_POST
def lead_estado(request, pk: int):
    lead = get_object_or_404(Lead, pk=pk)
    nuevo = request.POST.get("status", "")
    if nuevo not in STATUS:
        return HttpResponseBadRequest("Estado inválido")
    _cambiar_estado(lead, nuevo)
    return _responder_ficha(request, lead)


@staff_member_required
@require_POST
def lead_descartar(request, pk: int):
    """Descartar con motivo: el lead no vuelve y el motivo le enseña a Jarvis (apps/leads/aprender.py)."""
    lead = get_object_or_404(Lead, pk=pk)
    if lead.status != ct.LeadStatus.DESCARTADO.value:
        aprender.descartar(lead, request.POST.get("motivo", ""))
    return _responder_ficha(request, lead, nuevas_reglas=_detectar())


def _detectar() -> list[str]:
    """Busca patrones nuevos; devuelve qué notó Jarvis, para avisarlo en la ficha."""
    return [f"Ya descartaste {r.negativos} de {aprender.describir(r)}." for r in aprender.detectar()]


@staff_member_required
@require_POST
def lead_resultado(request, pk: int):
    """Botones "¿Cómo te fue?" de la ficha y de la ruta del día."""
    lead = get_object_or_404(Lead, pk=pk)
    try:
        resultados.registrar(lead, request.POST.get("resultado", ""), request.POST.get("motivo", ""),
                             request.POST.get("que_paso", ""))
    except ValueError:
        return HttpResponseBadRequest("Resultado inválido")
    nuevas = _detectar() if lead.resultado == "no_interesa" else []
    volver = request.POST.get("volver", "")
    if volver.startswith("/panel/"):
        return redirect(volver)
    return _responder_ficha(request, lead, nuevas_reglas=nuevas)


PLAN_MSGS = {
    "sin_presupuesto": "No queda presupuesto de investigación este mes (tope de dossiers).",
    "apagado": "La investigación de leads está apagada (DEMOS_ACTIVO).",
    "en_curso": "Ya se está preparando.",
}


@staff_member_required
@require_POST
def lead_preparar(request, pk: int):
    """Botón "Preparar la visita": Jarvis investiga el lead y arma el plan de abordaje (en el worker)."""
    lead = get_object_or_404(Lead, pk=pk)
    estado = demos.pedir_plan(lead)
    lead.refresh_from_db()
    return _responder_ficha(request, lead, plan_msg=PLAN_MSGS.get(estado, ""))


def ruta_ctx(localidad: str) -> dict:
    locs = resultados.localidades()
    elegida = localidad if any(l == localidad for l, _ in locs) else (locs[0][0] if locs else "")
    return {
        "localidades": locs,
        "ruta": resultados.ruta(elegida) if elegida else None,
        "resultados": [(k, v["label"]) for k, v in resultados.RESULTADOS.items()],
        "aprendizaje": resultados.aprendizaje(),
        "motivos_no": resultados.MOTIVOS_NO,
        "consejos": consejo.recientes(3),
    }


@staff_member_required
@require_POST
def lead_nota(request, pk: int):
    lead = get_object_or_404(Lead, pk=pk)
    texto = (request.POST.get("texto") or "").strip()
    if not texto:
        return HttpResponse("La nota está vacía.", status=400)
    Interaction.objects.create(lead=lead, kind=ct.InteractionKind.NOTA.value, text=texto[:4000],
                               extra={"origen": "panel"})
    return _responder_ficha(request, lead)


DEMO_GRUPOS = (
    ("por_armar", "Por armar", "Copiá el brief de la ficha y diseñala con Claude."),
    ("hecha", "Armadas", "Las marcaste como hechas."),
    ("no_va", "No van", "Sin demo: no necesitan nada o lo descartaste."),
)


def demos_ctx() -> dict:
    con_dossier = Lead.objects.exclude(dossier={}).order_by("-score", "-updated_at")
    grupos = {k: [] for k, _, _ in DEMO_GRUPOS}
    for lead in con_dossier[:150]:
        d = lead.dossier or {}
        estado = (lead.demo or {}).get("estado")
        if estado in ("hecha", "no_va"):
            grupos[estado].append(lead)
        elif d.get("error") or d.get("necesidad") in (None, "ninguno"):
            grupos["no_va"].append(lead)
        else:
            grupos["por_armar"].append(lead)
    return {"grupos_demo": [{"estado": k, "titulo": t, "ayuda": a, "leads": grupos[k][:40]} for k, t, a in DEMO_GRUPOS]}


# --- Lo que aprendió (apps/leads/aprender.py) --------------------------------------------------------


def _regla_ctx(r: ReglaLead) -> dict:
    return {"regla": r, "texto": aprender.describir(r)}


def aprendizaje_ctx() -> dict:
    res = aprender.resumen()
    for clave in ("propuestas", "activas", "rechazadas"):
        res[clave] = [_regla_ctx(r) for r in res[clave]]
    res["visitas"] = resultados.aprendizaje()
    return res


@staff_member_required
@require_POST
def regla_decidir(request, pk: int):
    """Botones de una regla aprendida: bajar puntaje, no buscar más, seguir igual (o deshacer)."""
    regla = get_object_or_404(ReglaLead, pk=pk)
    try:
        out = aprender.decidir(regla, request.POST.get("estado", ""))
    except ValueError:
        return HttpResponseBadRequest("Opción inválida")
    messages.success(request, aprender.mensaje_decision(regla, out))
    volver = request.POST.get("volver", "")
    if volver.startswith("/panel/"):
        return redirect(volver)
    return redirect(reverse("panel:leads") + "?vista=aprendizaje")
