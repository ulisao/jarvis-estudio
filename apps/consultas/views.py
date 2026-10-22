"""POST /api/ulisao/consultas/ — recibe las consultas del chat de la web del estudio."""

from __future__ import annotations

import hashlib
import json
import logging
import time
from datetime import timezone as dt_timezone

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.csrf import csrf_exempt

from .instagram import normalizar_instagram
from .models import MAX_LEN, Consulta, Necesidad

log = logging.getLogger(__name__)

MAX_BODY = 8 * 1024
CAMPOS = ("nombre", "negocio", "necesidad", "detalle", "contacto", "horario", "instagram", "canal", "pagina", "creado")
OBLIGATORIOS = ("nombre", "necesidad", "contacto")


def _cors(request, response: HttpResponse) -> HttpResponse:
    origin = request.headers.get("Origin", "")
    allowed = [o.rstrip("/") for o in settings.CONSULTAS_ORIGINS]
    if origin and ("*" in allowed or origin.rstrip("/") in allowed):
        response["Access-Control-Allow-Origin"] = origin
        response["Access-Control-Allow-Methods"] = "POST, OPTIONS"
        response["Access-Control-Allow-Headers"] = "Content-Type"
        response["Access-Control-Max-Age"] = "600"
    response["Vary"] = "Origin"
    return response


def _error(request, mensaje: str, status: int = 400) -> HttpResponse:
    return _cors(request, JsonResponse({"error": mensaje}, status=status))


def _ip_hash(request) -> str:
    ip = request.headers.get("Cf-Connecting-Ip") or request.META.get("REMOTE_ADDR", "")
    return hashlib.sha256((settings.SECRET_KEY + ip.strip()).encode()).hexdigest()


def _limite_excedido(ip_hash: str) -> bool:
    key = f"consultas:ip:{ip_hash}:{int(time.time() // 3600)}"
    cache.add(key, 0, timeout=3700)
    try:
        usados = cache.incr(key)
    except ValueError:  # expiró entre add e incr
        cache.set(key, 1, timeout=3700)
        usados = 1
    return usados > settings.CONSULTAS_MAX_POR_IP_HORA


def _parse(request) -> tuple[dict | None, str]:
    declarado = request.META.get("CONTENT_LENGTH") or "0"
    if declarado.isdigit() and int(declarado) > MAX_BODY:
        return None, "cuerpo demasiado grande"
    cuerpo = request.body
    if len(cuerpo) > MAX_BODY:
        return None, "cuerpo demasiado grande"
    try:
        data = json.loads(cuerpo.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None, "JSON inválido"
    if not isinstance(data, dict):
        return None, "se esperaba un objeto JSON"
    limpio: dict[str, str] = {}
    for campo in CAMPOS:
        valor = data.get(campo, "")
        if valor is None:
            valor = ""
        if not isinstance(valor, str):
            return None, f"{campo} debe ser texto"
        limpio[campo] = valor.strip()
    for campo in OBLIGATORIOS:
        if not limpio[campo]:
            return None, f"falta {campo}"
    return limpio, ""


def _lanzar(consulta_id: int) -> None:
    from .tasks import procesar_consulta

    try:
        procesar_consulta.delay(consulta_id)
    except Exception:
        log.exception("consultas: no se pudo encolar procesar_consulta(%s)", consulta_id)


@csrf_exempt
def consultas(request):
    if request.method == "OPTIONS":
        return _cors(request, HttpResponse(status=204))
    if request.method != "POST":
        response = HttpResponse(status=405)
        response["Allow"] = "POST, OPTIONS"
        return _cors(request, response)

    ip_hash = _ip_hash(request)
    if _limite_excedido(ip_hash):
        return _error(request, "demasiadas consultas, probá más tarde", 429)

    data, problema = _parse(request)
    if data is None:
        return _error(request, problema)

    necesidad = data["necesidad"].lower()
    if necesidad not in Necesidad.values:
        necesidad = Necesidad.OTRA
    creado = parse_datetime(data["creado"]) if data["creado"] else None
    if creado is not None and timezone.is_naive(creado):
        creado = timezone.make_aware(creado, dt_timezone.utc)

    consulta = Consulta.objects.create(
        necesidad=necesidad,
        creado_cliente=creado,
        ip_hash=ip_hash,
        instagram=normalizar_instagram(data["instagram"]) or "",
        **{campo: data[campo][:largo] for campo, largo in MAX_LEN.items()},
    )
    transaction.on_commit(lambda: _lanzar(consulta.id))
    return _cors(request, JsonResponse({"id": consulta.id}, status=201))
