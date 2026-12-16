"""Métricas del Instagram del estudio con la API de Instagram (2026-12).

Reemplaza la carga a mano: cada noche `sincronizar()` lista las publicaciones de los últimos
`INSTAGRAM_METRICAS_DIAS` días, pide sus insights y los guarda en `PublicacionIG`. Si una publicación
corresponde a una `PiezaContenido` (por el shortcode de `pieza.link`, o por la fecha si ese día hay una
sola pieza publicada sin link), copia las métricas a la pieza: así `estrategia.ranking()` aprende solo.
`consultas` sigue siendo manual (Instagram no sabe quién escribió por WhatsApp).

Dos variantes de login (`INSTAGRAM_LOGIN`, verificado el 2026-12-05 en developers.facebook.com):
- `unificado` (default; las apps nuevas de Meta solo ofrecen esta): host `graph.facebook.com`, token de
  usuario del sistema que no vence (no se renueva). La cuenta sale de `INSTAGRAM_USER_ID` o de
  `GET /<ver>/me/assigned_instagram_accounts` (`/me` no devuelve la cuenta de Instagram).
- `instagram` (apps viejas con "API setup with Instagram business login"): host `graph.instagram.com`,
  cuenta `me`, token de 60 días que se renueva solo (ver abajo).

API:
- `GET https://<host>/<ver>/<cuenta>/media?fields=...` (paginado con `paging.next`).
- `GET https://<host>/<ver>/<media-id>/insights?metric=...`. FEED: reach, saved, shares,
  views, total_interactions; REELS: lo mismo + ig_reels_avg_watch_time. Las historias se saltean (sus
  métricas duran 24 h). Si una métrica falla para una publicación, se reintenta con las básicas.
- Token (solo login `instagram`): Instagram User token largo (60 días). `GET https://graph.instagram.com/refresh_access_token
  ?grant_type=ig_refresh_token&access_token=...` lo renueva si tiene más de 24 h. Se renueva cada
  `RENOVAR_CADA` y se guarda cifrado en `CredencialInstagram`.

Sin costo de API: no pasa por `core.costs`. El token nunca va a logs ni a mensajes de error.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import httpx
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.estudio.models import PiezaContenido

from .models import CredencialInstagram, PublicacionIG

log = logging.getLogger(__name__)

BASE_URL = "https://graph.instagram.com"  # login de Instagram (apps viejas)
BASE_URL_UNIFICADO = "https://graph.facebook.com"  # login unificado (apps nuevas)
TIMEOUT_S = 30.0
RENOVAR_CADA = timedelta(days=7)
PAGINAS_MAX = 10
CAMPOS_MEDIA = "id,caption,media_type,media_product_type,permalink,timestamp,like_count,comments_count"
METRICAS_FEED = ("reach", "saved", "shares", "views", "total_interactions")
METRICAS_REELS = METRICAS_FEED + ("ig_reels_avg_watch_time",)
METRICAS_BASICAS = ("reach", "saved", "shares")
_SHORTCODE = re.compile(r"instagram\.com/(?:[^/?#]+/)?(?:p|reel|reels|tv)/([A-Za-z0-9_-]+)")


class InstagramApiError(RuntimeError):
    """La API respondió mal o no hay token. El mensaje nunca incluye el token."""


@dataclass
class ResultadoSync:
    publicaciones: int = 0
    piezas_actualizadas: int = 0
    sin_insights: int = 0


def shortcode_de(url: str | None) -> str:
    m = _SHORTCODE.search(str(url or ""))
    return m.group(1) if m else ""


# --- token ----------------------------------------------------------------------------------------


def _fernet() -> Fernet:
    key = hashlib.sha256(b"jarvis-instagram-token:" + str(settings.SECRET_KEY).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def guardar_token(token: str, expires_in: int | None = None) -> CredencialInstagram:
    vence = timezone.now() + timedelta(seconds=int(expires_in)) if expires_in else None
    cred, _ = CredencialInstagram.objects.update_or_create(
        pk=1, defaults={"token_enc": _fernet().encrypt(token.encode()).decode(), "vence": vence}
    )
    return cred


def _token_guardado() -> tuple[str, CredencialInstagram | None]:
    cred = CredencialInstagram.objects.filter(pk=1).first()
    if cred is None:
        return "", None
    try:
        return _fernet().decrypt(cred.token_enc.encode()).decode(), cred
    except InvalidToken:
        log.error("instagram: no se puede descifrar el token guardado (¿cambió SECRET_KEY?); se usa el del .env")
        return "", None


def configurado() -> bool:
    return bool(_token_guardado()[0] or getattr(settings, "INSTAGRAM_ACCESS_TOKEN", ""))


class InstagramApi:
    """Cliente mínimo. `http` se inyecta en tests (o se usa respx)."""

    def __init__(self, *, http: httpx.Client | None = None) -> None:
        self.http = http or httpx.Client(timeout=TIMEOUT_S)
        self.version = getattr(settings, "INSTAGRAM_API_VERSION", "v26.0")
        self.unificado = str(getattr(settings, "INSTAGRAM_LOGIN", "unificado")).strip().lower() != "instagram"
        self.base = BASE_URL_UNIFICADO if self.unificado else BASE_URL
        self._token: str | None = None
        self._cuenta: str | None = None

    # token

    def token(self) -> str:
        """Token vigente: el guardado (renovado) o, la primera vez, el del `.env`. Lo renueva si toca
        (una vez por instancia: una corrida no reintenta la renovación en cada request)."""
        if self._token:
            return self._token
        guardado, cred = _token_guardado()
        token = guardado or getattr(settings, "INSTAGRAM_ACCESS_TOKEN", "")
        if not token:
            raise InstagramApiError("falta INSTAGRAM_ACCESS_TOKEN en .env")
        if self.unificado:
            # El token de usuario del sistema no vence: se guarda cifrado la primera vez y listo.
            if cred is None:
                guardar_token(token)
        elif cred is None or timezone.now() - cred.renovado >= RENOVAR_CADA:
            token = self._renovar(token, primera=cred is None)
        self._token = token
        return token

    def _renovar(self, token: str, *, primera: bool) -> str:
        try:
            data = self._get(
                f"{BASE_URL}/refresh_access_token", {"grant_type": "ig_refresh_token", "access_token": token}
            )
        except InstagramApiError as exc:
            # Un token recién generado (< 24 h) no se puede renovar: se guarda igual y se reintenta la semana que viene.
            log.warning("instagram: no se pudo renovar el token (%s); se sigue con el actual", exc)
            if primera:
                guardar_token(token)
            return token
        nuevo = str(data.get("access_token") or "")
        if not nuevo:
            if primera:
                guardar_token(token)
            return token
        guardar_token(nuevo, data.get("expires_in"))
        return nuevo

    def cuenta(self) -> str:
        """Id de la cuenta de Instagram: `me` con login de Instagram; con login unificado,
        `INSTAGRAM_USER_ID` o la primera de `/me/assigned_instagram_accounts`."""
        if self._cuenta:
            return self._cuenta
        if not self.unificado:
            self._cuenta = "me"
            return self._cuenta
        fija = str(getattr(settings, "INSTAGRAM_USER_ID", "") or "").strip()
        if fija:
            self._cuenta = fija
            return fija
        data = self._get(
            f"{self.base}/{self.version}/me/assigned_instagram_accounts",
            {"fields": "id,username", "access_token": self.token()},
        )
        cuentas = [c for c in data.get("data") or [] if isinstance(c, dict) and c.get("id")]
        if not cuentas:
            raise InstagramApiError("el token no tiene ninguna cuenta de Instagram asignada")
        if len(cuentas) > 1:
            log.warning("instagram: el token tiene %d cuentas; se usa la primera (fijá INSTAGRAM_USER_ID)", len(cuentas))
        self._cuenta = str(cuentas[0]["id"])
        return self._cuenta

    # requests

    def _get(self, url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        return self._pedir("GET", url, params)

    def _post(self, url: str, data: dict[str, Any]) -> dict[str, Any]:
        """POST con el formulario en el cuerpo (publicación de contenido, `publicar.py`)."""
        return self._pedir("POST", url, data)

    def _pedir(self, metodo: str, url: str, params: dict[str, Any] | None) -> dict[str, Any]:
        try:
            if metodo == "POST":
                resp = self.http.post(url, data=params, timeout=TIMEOUT_S)
            else:
                resp = self.http.get(url, params=params, timeout=TIMEOUT_S)
        except httpx.HTTPError as exc:
            raise InstagramApiError(f"error de red ({type(exc).__name__})") from None
        if resp.status_code >= 400:
            detalle = ""
            try:
                err = resp.json().get("error") or {}
                detalle = f": {str(err.get('message') or '')[:160]}"
            except ValueError:
                pass
            raise InstagramApiError(f"Instagram respondió {resp.status_code}{detalle}")
        try:
            data = resp.json()
        except ValueError:
            raise InstagramApiError("respuesta que no es JSON") from None
        if not isinstance(data, dict):
            raise InstagramApiError("respuesta inesperada")
        return data

    def publicaciones(self, desde: datetime) -> list[dict[str, Any]]:
        """Publicaciones desde `desde` (las más nuevas primero)."""
        token = self.token()
        url: str | None = f"{self.base}/{self.version}/{self.cuenta()}/media"
        params: dict[str, Any] | None = {"fields": CAMPOS_MEDIA, "limit": 50, "access_token": token}
        out: list[dict[str, Any]] = []
        for _ in range(PAGINAS_MAX):
            if not url:
                break
            data = self._get(url, params)
            items = [i for i in data.get("data") or [] if isinstance(i, dict) and i.get("id")]
            viejas = False
            for item in items:
                fecha = parse_datetime(str(item.get("timestamp") or "")) if item.get("timestamp") else None
                if fecha and fecha < desde:
                    viejas = True
                    continue
                out.append(item)
            if viejas:
                break
            siguiente = (data.get("paging") or {}).get("next")
            url, params = (str(siguiente), None) if siguiente else (None, None)
        return out

    def insights(self, media: dict[str, Any]) -> dict[str, int]:
        """`{metrica: valor}`; vacío si Instagram no da insights para esa publicación."""
        producto = str(media.get("media_product_type") or "FEED").upper()
        metricas = METRICAS_REELS if producto == "REELS" else METRICAS_FEED
        token = self.token()
        url = f"{self.base}/{self.version}/{media['id']}/insights"
        for pedido in (metricas, METRICAS_BASICAS):
            try:
                data = self._get(url, {"metric": ",".join(pedido), "access_token": token})
            except InstagramApiError as exc:
                log.info("instagram: sin insights (%s) para %s: %s", ",".join(pedido), media.get("id"), exc)
                continue
            valores: dict[str, int] = {}
            for fila in data.get("data") or []:
                if not isinstance(fila, dict):
                    continue
                vals = fila.get("values") or []
                valor = vals[0].get("value") if vals and isinstance(vals[0], dict) else fila.get("total_value", {}).get("value")
                if isinstance(valor, (int, float)):
                    valores[str(fila.get("name"))] = int(valor)
            return valores
        return {}


# --- sincronización -------------------------------------------------------------------------------


def _pieza_para(pub: PublicacionIG) -> PiezaContenido | None:
    if pub.pieza_id:
        return pub.pieza
    if pub.shortcode:
        for pieza in PiezaContenido.objects.exclude(link=""):
            if shortcode_de(pieza.link) == pub.shortcode:
                return pieza
    if pub.fecha:
        dia = timezone.localtime(pub.fecha).date()
        candidatas = list(
            PiezaContenido.objects.filter(fecha=dia, link="", publicaciones_ig__isnull=True).exclude(
                estado=PiezaContenido.Estado.IDEA
            )
        )
        if len(candidatas) == 1:
            return candidatas[0]
    return None


def _copiar_a_pieza(pub: PublicacionIG, pieza: PiezaContenido) -> None:
    campos = {
        "likes": pub.likes, "comentarios": pub.comentarios, "guardados": pub.guardados,
        "compartidos": pub.compartidos, "alcance": pub.alcance,
    }
    cambios = [c for c, v in campos.items() if v is not None]
    for c in cambios:
        setattr(pieza, c, campos[c])
    if not pieza.link and pub.permalink:
        pieza.link = pub.permalink
        cambios.append("link")
    if pieza.estado != PiezaContenido.Estado.PUBLICADO:
        pieza.estado = PiezaContenido.Estado.PUBLICADO
        cambios.append("estado")
    pieza.metricas_actualizadas = timezone.now()
    pieza.save(update_fields=[*cambios, "metricas_actualizadas"])


def sincronizar(api: InstagramApi | None = None) -> ResultadoSync:
    """Trae publicaciones e insights y actualiza `PublicacionIG` y las piezas que correspondan."""
    api = api or InstagramApi()
    desde = timezone.now() - timedelta(days=int(getattr(settings, "INSTAGRAM_METRICAS_DIAS", 90)))
    res = ResultadoSync()
    for media in api.publicaciones(desde):
        if str(media.get("media_product_type") or "").upper() == "STORY":
            continue
        valores = api.insights(media)
        if not valores:
            res.sin_insights += 1
        permalink = str(media.get("permalink") or "")
        fecha = parse_datetime(str(media.get("timestamp") or "")) if media.get("timestamp") else None
        pub, _ = PublicacionIG.objects.update_or_create(
            ig_id=str(media["id"]),
            defaults={
                "permalink": permalink[:300],
                "shortcode": shortcode_de(permalink),
                "tipo": str(media.get("media_type") or "")[:20],
                "producto": str(media.get("media_product_type") or "")[:10],
                "fecha": fecha,
                "caption": str(media.get("caption") or ""),
                "likes": media.get("like_count") if isinstance(media.get("like_count"), int) else None,
                "comentarios": media.get("comments_count") if isinstance(media.get("comments_count"), int) else None,
                "alcance": valores.get("reach"),
                "guardados": valores.get("saved"),
                "compartidos": valores.get("shares"),
                "vistas": valores.get("views"),
                "interacciones": valores.get("total_interactions"),
                "tiempo_medio_ms": valores.get("ig_reels_avg_watch_time"),
            },
        )
        res.publicaciones += 1
        pieza = _pieza_para(pub)
        if pieza is not None:
            if pub.pieza_id != pieza.pk:
                pub.pieza = pieza
                pub.save(update_fields=["pieza"])
            _copiar_a_pieza(pub, pieza)
            res.piezas_actualizadas += 1
    return res


MADURA_DIAS = 2  # antes de 48 h un post todavía está juntando alcance: no se lo compara


def resumen_propio(dias: int = 30) -> dict[str, Any]:
    """Tus publicaciones de los últimos `dias` para el brief, los guiones y las ideas: totales y las
    mejores y peores por envíos y guardados. Cuentan todas, también las que Ulises subió por su
    cuenta sin pasar por el plan (`planificada: false`). Las de menos de 48 h van aparte en
    `recientes`: todavía están creciendo y no se comparan."""
    ahora = timezone.now()
    pubs = list(PublicacionIG.objects.filter(fecha__gte=ahora - timedelta(days=dias)))
    if not pubs:
        return {}

    def tasa(p: PublicacionIG) -> float:
        if not p.alcance:
            return 0.0
        return round(((p.compartidos or 0) * 2 + (p.guardados or 0)) * 100 / p.alcance, 2)

    def fila(p: PublicacionIG) -> dict[str, Any]:
        return {
            "fecha": timezone.localtime(p.fecha).date().isoformat() if p.fecha else "",
            "tipo": p.producto or p.tipo,
            "planificada": p.pieza_id is not None,
            "caption": " ".join((p.caption or "").split())[:160],
            "alcance": p.alcance, "guardados": p.guardados, "compartidos": p.compartidos,
            "likes": p.likes, "comentarios": p.comentarios, "vistas": p.vistas,
            "envios_y_guardados_cada_100": tasa(p),
        }

    madura = ahora - timedelta(days=MADURA_DIAS)
    maduras = [p for p in pubs if p.fecha and p.fecha <= madura]
    filas = [fila(p) for p in sorted(maduras, key=tasa, reverse=True)]
    out: dict[str, Any] = {
        "publicaciones": len(pubs), "mejores": filas[:3], "peores": filas[-3:] if len(filas) > 3 else [],
    }
    recientes = [fila(p) for p in pubs if p not in maduras]
    if recientes:
        out["recientes"] = recientes[:3]
    return out
