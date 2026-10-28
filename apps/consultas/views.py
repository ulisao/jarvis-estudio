"""POST /api/ulisao/consultas/ — recibe las consultas del chat de la web del estudio."""

from __future__ import annotations

import hashlib
import ipaddress
import json
import logging
import time
from datetime import timedelta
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


def _hash(texto: str) -> str:
    return hashlib.sha256((settings.SECRET_KEY + texto).encode()).hexdigest()


def _ip_cliente(request) -> str:
    return (request.headers.get("Cf-Connecting-Ip") or request.META.get("REMOTE_ADDR", "")).strip()


def _red(ip: str) -> str:
    """Para el límite por hora: IPv6 se agrupa por /64 (un cliente suele tener la red entera
    y rotar la dirección no tiene que saltear el límite); IPv4, la dirección sola."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if addr.version == 4:
        return str(addr)
    if addr.ipv4_mapped is not None:
        return str(addr.ipv4_mapped)
    return str(ipaddress.IPv6Network((int(addr) >> 64 << 64, 64)))


def _limite_excedido(ip: str) -> bool:
    key = f"consultas:ip:{_hash(_red(ip))}:{int(time.time() // 3600)}"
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
        if "\x00" in valor:  # Postgres no guarda bytes nulos en texto (DataError -> 500)
            return None, f"{campo} tiene caracteres inválidos"
        limpio[campo] = valor.strip()
    for campo in OBLIGATORIOS:
        if not limpio[campo]:
            return None, f"falta {campo}"
    return limpio, ""


def _creado(texto: str):
    """Fecha del cliente o `None`: lo mal formado o fuera de rango se ignora (nunca un 500)."""
    try:
        creado = parse_datetime(texto) if texto else None
        if creado is not None:
            if timezone.is_naive(creado):
                creado = timezone.make_aware(creado, dt_timezone.utc)
            creado.astimezone(dt_timezone.utc)  # la base la guarda en UTC: que no se salga de rango
    except (ValueError, OverflowError):
        return None
    return creado


def _repetida(data: dict[str, str]) -> bool:
    """La misma consulta (contacto y detalle) ya entró en las últimas 24 horas."""
    return Consulta.objects.filter(
        recibida__gte=timezone.now() - timedelta(days=1),
        contacto=data["contacto"][: MAX_LEN["contacto"]],
        detalle=data["detalle"][: MAX_LEN["detalle"]],
    ).exists()


def _tope_del_dia() -> bool:
    inicio = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    return Consulta.objects.filter(recibida__gte=inicio).count() >= settings.CONSULTAS_MAX_POR_DIA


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

    ip = _ip_cliente(request)
    if _limite_excedido(ip):
        return _error(request, "demasiadas consultas, probá más tarde", 429)

    data, problema = _parse(request)
    if data is None:
        return _error(request, problema)
    # Repetida: para la web es un envío correcto, pero no se guarda ni genera otro plan.
    if _repetida(data):
        return _cors(request, JsonResponse({"ok": True}, status=200))
    if _tope_del_dia():
        log.warning("consultas: tope diario de %s consultas alcanzado", settings.CONSULTAS_MAX_POR_DIA)
        return _error(request, "demasiadas consultas hoy, probá mañana", 429)

    necesidad = data["necesidad"].lower()
    if necesidad not in Necesidad.values:
        necesidad = Necesidad.OTRA

    consulta = Consulta.objects.create(
        necesidad=necesidad,
        creado_cliente=_creado(data["creado"]),
        ip_hash=_hash(ip),
        instagram=normalizar_instagram(data["instagram"]) or "",
        **{campo: data[campo][:largo] for campo, largo in MAX_LEN.items()},
    )
    transaction.on_commit(lambda: _lanzar(consulta.id))
    # Sin el id: es secuencial y mostraría cuántas consultas llegan (la web no lo usa).
    return _cors(request, JsonResponse({"ok": True}, status=201))
