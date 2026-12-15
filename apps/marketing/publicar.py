"""Publicar en Instagram lo que Ulises aprobó (2026-12).

Regla de oro: **nada sube sin aprobación**. La única puerta de entrada es `programar(render)`, que
llama `pipeline.aprobar()` (botón Aprobar del panel). Desde ahí:

- Si la pieza tiene día (y hora) del plan, queda programada para ese momento.
- Si no tiene fecha, espera el botón "Publicar ahora" de la bandeja.
- `publicar_pendientes()` corre cada 5 minutos (beat) y sube las vencidas, solo con
  `IG_PUBLICAR_ACTIVO=true` (por defecto false: hasta que Meta dé el permiso, no intenta nada).
- Si falla, queda en `error` con el motivo y aparece en la bandeja con "Reintentar". No reintenta
  sola: una historia de varias pantallas a medio subir no se duplica.

API (Content Publishing, verificado 2026-12-06 en developers.facebook.com):
1. `POST /<ig>/media` crea un contenedor por archivo: `image_url` (solo JPEG) o `video_url` +
   `media_type` (`VIDEO` en carrusel, `STORIES` en historias). En carrusel cada hijo lleva
   `is_carousel_item=true` y después un contenedor `media_type=CAROUSEL` con `children` (hasta 20).
2. `GET /<contenedor>?fields=status_code` hasta `FINISHED` (videos tardan).
3. `POST /<ig>/media_publish` con `creation_id`. Tope de Meta: 100 publicaciones por 24 h.
Meta baja los archivos de una URL pública: los servimos firmados y con vencimiento en
`/ig/m/<firma>` (`publico.py`), convirtiendo PNG a JPEG. Esa ruta tiene que estar publicada en el túnel.
Permisos (login unificado): `instagram_basic`, `instagram_content_publish`, `pages_read_engagement`.
Sin costo de API (no pasa por `core.costs`).
"""

from __future__ import annotations

import logging
import time as _time
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.utils import timezone

from apps.estudio.models import PiezaContenido

from .instagram_api import InstagramApi, InstagramApiError
from .models import PublicacionProgramada, RenderPieza, SlotPublicacion

log = logging.getLogger(__name__)
P = PublicacionProgramada.Estado

SALT = "jarvis-ig-media"
FIRMA_VALIDA = timedelta(days=3)
IMAGENES = (".png", ".jpg", ".jpeg")
VIDEOS = (".mp4", ".mov")
MAX_CARRUSEL = 20
ESPERAS = 20  # veces que se pregunta el estado del contenedor
PAUSA_S = 6.0
PUBLICANDO_TRABADA = timedelta(minutes=30)


class PublicacionError(RuntimeError):
    pass


def activo() -> bool:
    return bool(getattr(settings, "IG_PUBLICAR_ACTIVO", False))


# --- programar (solo desde la aprobación) ---------------------------------------------------------


def _cuando(pieza: PiezaContenido) -> datetime | None:
    if not pieza.fecha:
        return None
    from apps.estudio.hoy import hora_default

    hora = pieza.hora or hora_default()
    return datetime.combine(pieza.fecha, hora, tzinfo=ZoneInfo(settings.TIME_ZONE))


def medios(render: RenderPieza) -> list[str]:
    """Nombres de las imágenes/videos del render, en orden (sin el guion ni otros archivos)."""
    return [Path(a).name for a in render.archivos or [] if Path(a).suffix.lower() in IMAGENES + VIDEOS]


def programar(render: RenderPieza) -> PublicacionProgramada | None:
    """Ulises aprobó `render`: queda programado. Cancela lo programado de versiones anteriores."""
    if not medios(render):
        return None
    PublicacionProgramada.objects.filter(pieza_id=render.pieza_id, estado__in=(P.PROGRAMADA, P.ERROR)).exclude(
        render=render
    ).update(estado=P.CANCELADA)
    pieza = PiezaContenido.objects.get(pk=render.pieza_id)
    prog, _ = PublicacionProgramada.objects.update_or_create(
        render=render, defaults={"pieza": pieza, "cuando": _cuando(pieza), "estado": P.PROGRAMADA, "error": ""}
    )
    return prog


def publicar_ahora(prog: PublicacionProgramada) -> None:
    """Botón del panel: la pone para ya y la encola (si Celery no está, la sube el próximo beat)."""
    if prog.estado not in (P.PROGRAMADA, P.ERROR):
        raise ValueError("esa publicación ya no está pendiente")
    prog.cuando = timezone.now()
    prog.estado = P.PROGRAMADA
    prog.error = ""
    prog.save(update_fields=["cuando", "estado", "error", "actualizado"])
    if not activo():
        return
    from . import tasks

    try:
        tasks.publicar_una.delay(prog.pk)
    except Exception:  # Celery caído: la toma el beat
        log.exception("no se pudo encolar la publicación %s", prog.pk)


def cancelar(prog: PublicacionProgramada) -> None:
    if prog.estado in (P.PROGRAMADA, P.ERROR):
        prog.estado = P.CANCELADA
        prog.save(update_fields=["estado", "actualizado"])


# --- URLs públicas firmadas ----------------------------------------------------------------------


def firmar(pieza_id: int, version: int, nombre: str) -> str:
    return signing.dumps([pieza_id, version, nombre], salt=SALT, compress=False)


def leer_firma(firma: str) -> tuple[int, int, str]:
    """`(pieza, version, nombre)` o `signing.BadSignature` (incluye vencida)."""
    pieza, version, nombre = signing.loads(firma, salt=SALT, max_age=FIRMA_VALIDA)
    return int(pieza), int(version), str(nombre)


def url_publica(render: RenderPieza, nombre: str) -> str:
    from django.urls import reverse

    base = str(getattr(settings, "PUBLIC_BASE_URL", "")).rstrip("/")
    return base + reverse("ig_media", args=[firmar(render.pieza_id, render.version, nombre)])


# --- subir ---------------------------------------------------------------------------------------


class Publicador:
    def __init__(self, api: InstagramApi | None = None, esperar: Callable[[float], None] = _time.sleep) -> None:
        self.api = api or InstagramApi()
        self.esperar = esperar

    def _url(self, sufijo: str) -> str:
        return f"{self.api.base}/{self.api.version}/{sufijo}"

    def _contenedor(self, datos: dict[str, Any]) -> str:
        datos = {**datos, "access_token": self.api.token()}
        cid = str(self.api._post(self._url(f"{self.api.cuenta()}/media"), datos).get("id") or "")
        if not cid:
            raise PublicacionError("Instagram no devolvió el id del contenedor")
        return cid

    def _listo(self, cid: str) -> None:
        for intento in range(ESPERAS):
            estado = str(self.api._get(self._url(cid), {"fields": "status_code", "access_token": self.api.token()})
                         .get("status_code") or "")
            if estado in ("FINISHED", "PUBLISHED"):
                return
            if estado in ("ERROR", "EXPIRED"):
                raise PublicacionError(f"Instagram no pudo procesar el archivo ({estado})")
            if intento < ESPERAS - 1:
                self.esperar(PAUSA_S)
        raise PublicacionError("Instagram tardó demasiado en procesar el archivo")

    def _publicar(self, cid: str) -> str:
        data = self.api._post(self._url(f"{self.api.cuenta()}/media_publish"),
                              {"creation_id": cid, "access_token": self.api.token()})
        mid = str(data.get("id") or "")
        if not mid:
            raise PublicacionError("Instagram no devolvió el id de la publicación")
        return mid

    def _permalink(self, mid: str) -> str:
        try:
            return str(self.api._get(self._url(mid), {"fields": "permalink", "access_token": self.api.token()})
                       .get("permalink") or "")
        except InstagramApiError:
            return ""

    @staticmethod
    def _item(url: str, nombre: str) -> dict[str, Any]:
        if Path(nombre).suffix.lower() in VIDEOS:
            return {"video_url": url}
        return {"image_url": url}

    def subir(self, render: RenderPieza, pieza: PiezaContenido, caption: str) -> tuple[str, str]:
        """Sube el render. Devuelve `(media_id, permalink)` de la publicación (la primera, en historias)."""
        nombres = medios(render)
        if not nombres:
            raise PublicacionError("el render no tiene imágenes ni videos")
        urls = [(n, url_publica(render, n)) for n in nombres]
        if pieza.formato == PiezaContenido.Formato.HISTORIA:
            primero = ""
            for nombre, url in urls:
                cid = self._contenedor({**self._item(url, nombre), "media_type": "STORIES"})
                self._listo(cid)
                mid = self._publicar(cid)
                primero = primero or mid
            return primero, ""
        if len(urls) == 1:
            nombre, url = urls[0]
            item = self._item(url, nombre)
            if "video_url" in item:
                item["media_type"] = "REELS"
            cid = self._contenedor({**item, "caption": caption})
        else:
            hijos = []
            for nombre, url in urls[:MAX_CARRUSEL]:
                item = self._item(url, nombre)
                if "video_url" in item:
                    item["media_type"] = "VIDEO"
                hijo = self._contenedor({**item, "is_carousel_item": "true"})
                self._listo(hijo)
                hijos.append(hijo)
            cid = self._contenedor({"media_type": "CAROUSEL", "children": ",".join(hijos), "caption": caption})
        self._listo(cid)
        mid = self._publicar(cid)
        return mid, self._permalink(mid)


def caption_de(prog: PublicacionProgramada) -> str:
    """El caption de la pieza (el que Ulises vio al aprobar) o el del guion. Nunca `pieza.texto`: ahí
    van notas internas ("Por qué: …") que no tienen que salir en Instagram."""
    pieza = prog.pieza
    return (pieza.caption or str((prog.render.guion or {}).get("caption") or "")).strip()[:2200]


def publicar(prog_id: int, publicador: Publicador | None = None) -> PublicacionProgramada:
    """Sube una publicación programada (si sigue pendiente). Marca pieza y plan como publicados."""
    with transaction.atomic():
        prog = PublicacionProgramada.objects.select_for_update().select_related("render", "pieza").get(pk=prog_id)
        if prog.estado != P.PROGRAMADA or prog.render.estado != RenderPieza.Estado.APROBADO:
            return prog
        prog.estado = P.PUBLICANDO
        prog.intentos += 1
        prog.save(update_fields=["estado", "intentos", "actualizado"])
    try:
        mid, link = (publicador or Publicador()).subir(prog.render, prog.pieza, caption_de(prog))
    except (InstagramApiError, PublicacionError) as exc:
        prog.estado = P.ERROR
        prog.error = str(exc)[:500]
        prog.save(update_fields=["estado", "error", "actualizado"])
        _avisar(f"No pude subir a Instagram «{prog.pieza.idea}»: {prog.error}. Está en el inicio para reintentar.")
        return prog
    ahora = timezone.now()
    prog.estado, prog.media_id, prog.permalink, prog.publicada_en, prog.error = P.PUBLICADA, mid, link, ahora, ""
    prog.save(update_fields=["estado", "media_id", "permalink", "publicada_en", "error", "actualizado"])
    campos = {"estado": PiezaContenido.Estado.PUBLICADO}
    if link:
        campos["link"] = link
    PiezaContenido.objects.filter(pk=prog.pieza_id).update(**campos)
    SlotPublicacion.objects.filter(pieza_id=prog.pieza_id).exclude(estado=SlotPublicacion.Estado.SALTEADO).update(
        estado=SlotPublicacion.Estado.PUBLICADO
    )
    _avisar(f"Subí a Instagram «{prog.pieza.idea}».", link)
    return prog


def _avisar(texto: str, link: str = "") -> None:
    try:
        from core.contracts import registry

        registry.get_notifier().send(texto + (f"\n{link}" if link else ""))
    except Exception:
        log.exception("publicar: no se pudo avisar")


def publicar_pendientes(ahora: datetime | None = None) -> int:
    """Beat cada 5 min: sube las programadas vencidas. Devuelve cuántas quedaron publicadas."""
    ahora = ahora or timezone.now()
    # Una que quedó "publicando" (worker reiniciado a mitad) pasa a error para que Ulises decida.
    PublicacionProgramada.objects.filter(estado=P.PUBLICANDO, actualizado__lt=ahora - PUBLICANDO_TRABADA).update(
        estado=P.ERROR, error="Se cortó a mitad de la subida: revisá en Instagram antes de reintentar."
    )
    if not activo():
        return 0
    hechas = 0
    for pk in PublicacionProgramada.objects.filter(estado=P.PROGRAMADA, cuando__lte=ahora).values_list("pk", flat=True):
        if publicar(pk).estado == P.PUBLICADA:
            hechas += 1
    return hechas
