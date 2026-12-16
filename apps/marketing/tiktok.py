"""Mandar a TikTok lo que Ulises aprobó, como borrador (2026-12).

Decisión de Ulises (2026-12-16): modo borrador. Publicar directo (`video.publish`) sin auditoría de
TikTok solo deja posts privados, y la auditoría rechaza "herramientas que suben a cuentas propias o del
equipo". En modo borrador (`video.upload`) Jarvis manda el reel o el carrusel a la bandeja de TikTok;
a Ulises le llega una notificación, la abre y toca Publicar (puede sumar un sonido en tendencia).

Qué va: reels (video) y carruseles/posts (fotos). Las historias no. Se manda a la misma hora que el plan
le dio a Instagram (`PublicacionProgramada.cuando`), solo con `TIKTOK_ACTIVO=true` y la cuenta conectada
desde el panel. Nada sin aprobación: solo mira lo que `publicar.programar()` ya programó.

API (Content Posting API, verificado 2026-12-16 en developers.tiktok.com):
- Login: `https://www.tiktok.com/v2/auth/authorize/` (client_key, scope, redirect_uri, state,
  response_type=code) → `POST https://open.tiktokapis.com/v2/oauth/token/` (form). Access token ~2 h,
  refresh token ~180 días y rota en cada renovación (hay que guardar el nuevo).
- Video: `POST /v2/post/publish/inbox/video/init/` con `source_info.source=FILE_UPLOAD`, `video_size`,
  `chunk_size`, `total_chunk_count` → `upload_url` (vence en 1 h) + `publish_id`; después `PUT` de cada
  parte con `Content-Range`. Este endpoint NO acepta caption: va en el aviso del panel para pegarla.
- Fotos: `POST /v2/post/publish/content/init/` con `post_mode=MEDIA_UPLOAD`, `media_type=PHOTO`,
  `source_info.source=PULL_FROM_URL` + `photo_images` (hasta 35) y `post_info.title/description`.
  TikTok baja las fotos de `/ig/m/<firma>` (JPEG): ese dominio tiene que estar verificado en la app.
- Estado: `POST /v2/post/publish/status/fetch/` → PROCESSING_UPLOAD/DOWNLOAD, SEND_TO_USER_INBOX,
  PUBLISH_COMPLETE, FAILED (+ fail_reason).
- Topes: 6 init por minuto por token, como mucho 5 borradores pendientes en 24 h, ~15 posts/día.
Sin costo de API (no pasa por `core.costs`). Los tokens nunca van a logs ni a mensajes de error.
"""

from __future__ import annotations

import base64
import hashlib
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.estudio.models import PiezaContenido

from . import publicar
from .models import CredencialTikTok, EnvioTikTok, PublicacionProgramada, RenderPieza

log = logging.getLogger(__name__)
E = EnvioTikTok.Estado
P = PublicacionProgramada.Estado
F = PiezaContenido.Formato

AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
API = "https://open.tiktokapis.com"
SCOPES = "user.info.basic,video.upload"
TIMEOUT_S = 60.0
FORMATOS = (F.REEL, F.CARRUSEL, F.POST)  # las historias no van a TikTok
MAX_FOTOS = 35
TITULO_MAX = 90
DESCRIPCION_MAX = 4000
# Partes del video: menos de 64 MB va entero; si no, partes de 10 MB y la última se lleva el resto.
PARTE_MAX = 64 * 1024 * 1024
PARTE = 10 * 1024 * 1024
MARGEN_TOKEN = timedelta(minutes=5)
VENTANA = timedelta(days=2)  # no manda programadas viejas (ej. al prender TIKTOK_ACTIVO)
POR_CORRIDA = 3
SEGUIR_HASTA = timedelta(days=7)  # cuánto tiempo pregunta si ya lo publicaste
ENVIANDO_TRABADO = timedelta(minutes=30)
TIPOS_VIDEO = {".mp4": "video/mp4", ".mov": "video/quicktime"}


class TikTokError(RuntimeError):
    pass


# --- configuración y tokens ----------------------------------------------------------------------


def configurado() -> bool:
    return bool(getattr(settings, "TIKTOK_CLIENT_KEY", "") and getattr(settings, "TIKTOK_CLIENT_SECRET", ""))


def credencial() -> CredencialTikTok | None:
    return CredencialTikTok.objects.filter(pk=1).first()


def conectado() -> bool:
    cred = credencial()
    return bool(cred and cred.vence_refresh > timezone.now())


def activo() -> bool:
    return bool(getattr(settings, "TIKTOK_ACTIVO", False)) and configurado() and conectado()


def _fernet() -> Fernet:
    key = hashlib.sha256(b"jarvis-tiktok-token:" + str(settings.SECRET_KEY).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def _cifrar(valor: str) -> str:
    return _fernet().encrypt(valor.encode()).decode()


def _descifrar(valor: str) -> str:
    try:
        return _fernet().decrypt(valor.encode()).decode()
    except InvalidToken:
        raise TikTokError("No pude leer el token de TikTok (¿cambió la SECRET_KEY?). Conectá TikTok de nuevo.") from None


def url_autorizar(redirect_uri: str, state: str) -> str:
    return AUTH_URL + "?" + urlencode({
        "client_key": settings.TIKTOK_CLIENT_KEY,
        "scope": SCOPES,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "state": state,
    })


def _token_post(datos: dict[str, str]) -> dict[str, Any]:
    datos = {"client_key": settings.TIKTOK_CLIENT_KEY, "client_secret": settings.TIKTOK_CLIENT_SECRET, **datos}
    try:
        resp = httpx.post(f"{API}/v2/oauth/token/", data=datos, timeout=TIMEOUT_S,
                          headers={"Content-Type": "application/x-www-form-urlencoded"})
    except httpx.HTTPError as exc:
        raise TikTokError(f"TikTok no respondió ({type(exc).__name__})") from None
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if resp.status_code >= 400 or data.get("error") or not data.get("access_token"):
        detalle = data.get("error_description") or data.get("error") or f"HTTP {resp.status_code}"
        raise TikTokError(f"TikTok rechazó el login: {detalle}")
    return data


def _guardar(data: dict[str, Any], nombre: str | None = None) -> CredencialTikTok:
    ahora = timezone.now()
    defaults: dict[str, Any] = {
        "access_enc": _cifrar(str(data["access_token"])),
        "refresh_enc": _cifrar(str(data.get("refresh_token") or "")),
        "open_id": str(data.get("open_id") or ""),
        "scope": str(data.get("scope") or "")[:200],
        "vence_access": ahora + timedelta(seconds=int(data.get("expires_in") or 7200)),
        "vence_refresh": ahora + timedelta(seconds=int(data.get("refresh_expires_in") or 180 * 86400)),
    }
    if nombre is not None:
        defaults["nombre"] = nombre[:150]
    cred, _ = CredencialTikTok.objects.update_or_create(pk=1, defaults=defaults)
    return cred


def conectar(code: str, redirect_uri: str) -> CredencialTikTok:
    """Vuelta del login de TikTok (panel): canjea el código, guarda los tokens y el nombre de la cuenta."""
    data = _token_post({"code": code, "grant_type": "authorization_code", "redirect_uri": redirect_uri})
    scope = str(data.get("scope") or "")
    if scope and "video.upload" not in scope.split(","):
        raise TikTokError("TikTok no dio permiso para subir borradores (video.upload). Revisá los permisos de la app.")
    cred = _guardar(data, nombre="")
    try:
        info = Cliente(cred=cred).get("/v2/user/info/", {"fields": "open_id,display_name"})
        cred.nombre = str((info.get("user") or {}).get("display_name") or "")[:150]
        cred.save(update_fields=["nombre", "renovado"])
    except TikTokError:
        log.warning("tiktok: no pude leer el nombre de la cuenta")
    return cred


def desconectar() -> None:
    CredencialTikTok.objects.filter(pk=1).delete()


def token_vigente(cred: CredencialTikTok | None = None) -> str:
    """El access token; si vence en menos de 5 minutos lo renueva (y guarda el refresh token nuevo)."""
    cred = cred or credencial()
    if not cred:
        raise TikTokError("TikTok no está conectado: conectalo desde Marketing en el panel.")
    if cred.vence_access - MARGEN_TOKEN > timezone.now():
        return _descifrar(cred.access_enc)
    if cred.vence_refresh <= timezone.now():
        raise TikTokError("Venció la conexión con TikTok: conectalo de nuevo desde Marketing en el panel.")
    data = _token_post({"grant_type": "refresh_token", "refresh_token": _descifrar(cred.refresh_enc)})
    if not data.get("refresh_token"):
        data["refresh_token"] = _descifrar(cred.refresh_enc)
    nuevo = _guardar(data)
    cred.access_enc, cred.vence_access = nuevo.access_enc, nuevo.vence_access
    return str(data["access_token"])


class Cliente:
    def __init__(self, cred: CredencialTikTok | None = None, http: httpx.Client | None = None) -> None:
        self.cred = cred
        self.http = http or httpx.Client(timeout=TIMEOUT_S)

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {token_vigente(self.cred)}", "Content-Type": "application/json; charset=UTF-8"}

    def _respuesta(self, resp: httpx.Response) -> dict[str, Any]:
        try:
            cuerpo = resp.json()
        except ValueError:
            cuerpo = {}
        error = cuerpo.get("error") or {}
        codigo = str(error.get("code") or "")
        if resp.status_code >= 400 or (codigo and codigo != "ok"):
            raise TikTokError(_explicar(codigo, str(error.get("message") or ""), resp.status_code))
        return cuerpo.get("data") or {}

    def post(self, ruta: str, cuerpo: dict[str, Any]) -> dict[str, Any]:
        try:
            resp = self.http.post(API + ruta, json=cuerpo, headers=self._headers())
        except httpx.HTTPError as exc:
            raise TikTokError(f"TikTok no respondió ({type(exc).__name__})") from None
        return self._respuesta(resp)

    def get(self, ruta: str, params: dict[str, str]) -> dict[str, Any]:
        try:
            resp = self.http.get(API + ruta, params=params, headers=self._headers())
        except httpx.HTTPError as exc:
            raise TikTokError(f"TikTok no respondió ({type(exc).__name__})") from None
        return self._respuesta(resp)

    def put_parte(self, url: str, datos: bytes, desde: int, total: int, tipo: str) -> None:
        hasta = desde + len(datos) - 1
        headers = {"Content-Type": tipo, "Content-Length": str(len(datos)),
                   "Content-Range": f"bytes {desde}-{hasta}/{total}"}
        try:
            resp = self.http.put(url, content=datos, headers=headers)
        except httpx.HTTPError as exc:
            raise TikTokError(f"Se cortó la subida del video a TikTok ({type(exc).__name__})") from None
        if resp.status_code >= 400:
            raise TikTokError(f"TikTok no aceptó una parte del video (HTTP {resp.status_code})")


MOTIVOS = {
    "access_token_invalid": "La conexión con TikTok no sirve más: conectalo de nuevo desde el panel.",
    "scope_not_authorized": "La app de TikTok no tiene el permiso video.upload aprobado.",
    "spam_risk_too_many_pending_share": "Hay 5 borradores sin publicar en tu bandeja de TikTok: publicá o borrá alguno y reintentá.",
    "spam_risk_user_banned_from_posting": "TikTok bloqueó las publicaciones de la cuenta.",
    "url_ownership_unverified": "TikTok no puede bajar las fotos: falta verificar el dominio de Jarvis en la app de TikTok.",
    "rate_limit_exceeded": "Demasiados envíos seguidos a TikTok: reintentá en un rato.",
    "file_format_check_failed": "TikTok no acepta el formato del archivo.",
    "duration_check_failed": "El video es demasiado largo o corto para TikTok.",
    "frame_rate_check_failed": "TikTok no acepta los cuadros por segundo del video.",
    "picture_size_check_failed": "TikTok no acepta el tamaño de las fotos.",
    "video_pull_failed": "TikTok no pudo bajar el video: reintentá.",
    "photo_pull_failed": "TikTok no pudo bajar las fotos: revisá que /ig/ esté publicado en el túnel y reintentá.",
    "publish_cancelled": "Se canceló en TikTok.",
    "auth_removed": "Sacaste el permiso de Jarvis en TikTok: conectalo de nuevo.",
    "spam_risk_too_many_posts": "TikTok frenó la cuenta por demasiados posts hoy: reintentá mañana.",
    "internal": "Error interno de TikTok: reintentá.",
}


def _explicar(codigo: str, mensaje: str, http: int | None = None) -> str:
    if codigo in MOTIVOS:
        return MOTIVOS[codigo]
    base = codigo or (f"HTTP {http}" if http else "error")
    return f"TikTok: {base}" + (f" ({mensaje[:200]})" if mensaje else "")


# --- enviar --------------------------------------------------------------------------------------


def _archivos(render: RenderPieza) -> tuple[list[str], list[str]]:
    """`(videos, imagenes)` del render, por nombre y en orden."""
    nombres = publicar.medios(render)
    videos = [n for n in nombres if Path(n).suffix.lower() in publicar.VIDEOS]
    imagenes = [n for n in nombres if Path(n).suffix.lower() in publicar.IMAGENES]
    return videos, imagenes


def tipo_de(prog: PublicacionProgramada) -> str | None:
    """Qué se manda: video (reel), fotos (carrusel/post) o nada (historias, sin archivos)."""
    if prog.pieza.formato not in FORMATOS:
        return None
    videos, imagenes = _archivos(prog.render)
    if prog.pieza.formato == F.REEL or (videos and not imagenes):
        return EnvioTikTok.Tipo.VIDEO if videos else None
    return EnvioTikTok.Tipo.FOTOS if imagenes else None


def _ruta(render: RenderPieza, nombre: str) -> Path:
    for archivo in render.archivos or []:
        if Path(archivo).name == nombre:
            return Path(settings.MEDIA_ROOT) / archivo
    raise TikTokError(f"No encuentro el archivo {nombre}")


def _partes(tamano: int) -> tuple[int, int]:
    """`(chunk_size, total_chunk_count)` según las reglas de TikTok (la última parte se lleva el resto)."""
    if tamano <= PARTE_MAX:
        return tamano, 1
    return PARTE, tamano // PARTE


def subir_video(cliente: Cliente, ruta: Path) -> str:
    tamano = ruta.stat().st_size
    if not tamano:
        raise TikTokError("El video está vacío")
    parte, cantidad = _partes(tamano)
    data = cliente.post("/v2/post/publish/inbox/video/init/", {"source_info": {
        "source": "FILE_UPLOAD", "video_size": tamano, "chunk_size": parte, "total_chunk_count": cantidad}})
    publish_id, url = str(data.get("publish_id") or ""), str(data.get("upload_url") or "")
    if not publish_id or not url:
        raise TikTokError("TikTok no devolvió dónde subir el video")
    tipo = TIPOS_VIDEO.get(ruta.suffix.lower(), "video/mp4")
    with ruta.open("rb") as fh:
        for i in range(cantidad):
            desde = i * parte
            largo = tamano - desde if i == cantidad - 1 else parte
            cliente.put_parte(url, fh.read(largo), desde, tamano, tipo)
    return publish_id


def _titulo(caption: str) -> str:
    primera = next((linea.strip() for linea in caption.splitlines() if linea.strip()), "")
    return primera[:TITULO_MAX]


def subir_fotos(cliente: Cliente, urls: list[str], caption: str) -> str:
    data = cliente.post("/v2/post/publish/content/init/", {
        "post_info": {"title": _titulo(caption), "description": caption[:DESCRIPCION_MAX]},
        "source_info": {"source": "PULL_FROM_URL", "photo_cover_index": 0, "photo_images": urls[:MAX_FOTOS]},
        "post_mode": "MEDIA_UPLOAD",
        "media_type": "PHOTO",
    })
    publish_id = str(data.get("publish_id") or "")
    if not publish_id:
        raise TikTokError("TikTok no devolvió el id del envío")
    return publish_id


def enviar(envio_id: int, cliente: Cliente | None = None) -> EnvioTikTok:
    """Manda un envío (estado `enviando`, sin publish_id) a la bandeja de TikTok."""
    with transaction.atomic():
        envio = (EnvioTikTok.objects.select_for_update()
                 .select_related("publicacion__render", "publicacion__pieza").get(pk=envio_id))
        if envio.estado != E.ENVIANDO or envio.publish_id:
            return envio
        envio.intentos += 1
        envio.save(update_fields=["intentos", "actualizado"])
    prog = envio.publicacion
    caption = publicar.caption_de(prog)
    try:
        cliente = cliente or Cliente()
        videos, imagenes = _archivos(prog.render)
        if envio.tipo == EnvioTikTok.Tipo.VIDEO:
            if not videos:
                raise TikTokError("La pieza no tiene video")
            publish_id = subir_video(cliente, _ruta(prog.render, videos[0]))
        else:
            if not imagenes:
                raise TikTokError("La pieza no tiene fotos")
            publish_id = subir_fotos(cliente, [publicar.url_publica(prog.render, n) for n in imagenes], caption)
    except TikTokError as exc:
        envio.estado, envio.error = E.ERROR, str(exc)[:500]
        envio.save(update_fields=["estado", "error", "actualizado"])
        publicar._avisar(f"No pude mandar a TikTok «{prog.pieza.idea}»: {envio.error} Está en Marketing para reintentar.")
        return envio
    envio.publish_id, envio.enviado_en, envio.error = publish_id, timezone.now(), ""
    envio.save(update_fields=["publish_id", "enviado_en", "error", "actualizado"])
    texto = f"Mandé a TikTok «{prog.pieza.idea}». Abrí la notificación de TikTok y tocá Publicar."
    if envio.tipo == EnvioTikTok.Tipo.VIDEO and caption:
        texto += f" La caption no viaja con los videos, pegala vos:\n\n{caption}"
    publicar._avisar(texto)
    return envio


def para_enviar(ahora: datetime | None = None):
    """Publicaciones aprobadas cuya hora llegó (últimos 2 días) y que todavía no fueron a TikTok."""
    ahora = ahora or timezone.now()
    return (PublicacionProgramada.objects
            .filter(cuando__lte=ahora, cuando__gte=ahora - VENTANA, estado__in=(P.PROGRAMADA, P.PUBLICANDO, P.PUBLICADA),
                    pieza__formato__in=FORMATOS, render__estado=RenderPieza.Estado.APROBADO, tiktok__isnull=True)
            .select_related("render", "pieza").order_by("cuando"))


def enviar_pendientes(ahora: datetime | None = None, cliente: Cliente | None = None) -> int:
    """Beat cada 5 min: manda lo que toca y actualiza el estado de lo mandado. Devuelve cuántos mandó."""
    ahora = ahora or timezone.now()
    EnvioTikTok.objects.filter(estado=E.ENVIANDO, publish_id="", actualizado__lt=ahora - ENVIANDO_TRABADO).update(
        estado=E.ERROR, error="Se cortó a mitad del envío: revisá tu bandeja de TikTok antes de reintentar.")
    if not activo():
        return 0
    cliente = cliente or Cliente()
    mandados = 0
    for prog in para_enviar(ahora)[:POR_CORRIDA]:
        tipo = tipo_de(prog)
        if not tipo:
            continue
        envio, creado = EnvioTikTok.objects.get_or_create(publicacion=prog, defaults={"tipo": tipo})
        if creado and enviar(envio.pk, cliente).estado != E.ERROR:
            mandados += 1
    actualizar_estados(ahora, cliente)
    return mandados


ESTADOS_TIKTOK = {
    "PROCESSING_UPLOAD": E.ENVIANDO,
    "PROCESSING_DOWNLOAD": E.ENVIANDO,
    "SEND_TO_USER_INBOX": E.EN_BANDEJA,
    "PUBLISH_COMPLETE": E.PUBLICADO,
    "FAILED": E.ERROR,
}


def actualizar_estados(ahora: datetime | None = None, cliente: Cliente | None = None) -> int:
    """Pregunta a TikTok cómo van los envíos de la última semana (en bandeja → publicado)."""
    ahora = ahora or timezone.now()
    cliente = cliente or Cliente()
    cambios = 0
    pendientes = EnvioTikTok.objects.filter(estado__in=(E.ENVIANDO, E.EN_BANDEJA), creado__gte=ahora - SEGUIR_HASTA
                                            ).exclude(publish_id="").select_related("publicacion__pieza")
    for envio in pendientes:
        try:
            data = cliente.post("/v2/post/publish/status/fetch/", {"publish_id": envio.publish_id})
        except TikTokError:
            log.warning("tiktok: no pude leer el estado del envío %s", envio.pk)
            continue
        nuevo = ESTADOS_TIKTOK.get(str(data.get("status") or ""))
        if not nuevo or nuevo == envio.estado:
            continue
        envio.estado = nuevo
        campos = ["estado", "actualizado"]
        if nuevo == E.ERROR:
            envio.error = _explicar(str(data.get("fail_reason") or ""), "")[:500]
            campos.append("error")
            publicar._avisar(f"TikTok no aceptó «{envio.publicacion.pieza.idea}»: {envio.error}")
        envio.save(update_fields=campos)
        cambios += 1
    return cambios


def reintentar(envio: EnvioTikTok) -> None:
    """Botón del panel: vuelve a mandar uno que falló."""
    if envio.estado != E.ERROR:
        raise ValueError("ese envío no falló")
    envio.estado, envio.error, envio.publish_id, envio.enviado_en = E.ENVIANDO, "", "", None
    envio.save(update_fields=["estado", "error", "publish_id", "enviado_en", "actualizado"])
    from . import tasks

    try:
        tasks.enviar_tiktok_uno.delay(envio.pk)
    except Exception:  # Celery caído
        log.exception("no se pudo encolar el envío a TikTok %s", envio.pk)


def descartar(envio: EnvioTikTok) -> None:
    if envio.estado in (E.ENVIANDO, E.ERROR, E.EN_BANDEJA):
        envio.estado = E.DESCARTADO
        envio.save(update_fields=["estado", "actualizado"])
