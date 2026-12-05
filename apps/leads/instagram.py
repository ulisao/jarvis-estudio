"""Perfiles públicos de Instagram vía Apify (5.D1).

Uso (lo que llama 5.T1):

    source = ApifyInstagramSource()
    profile = source.fetch("@ferre.tornillo")      # InstagramProfile
    images = source.download_images(profile)       # list[bytes], listas para la IA

Instagram automático de los leads (leads-ig, `ig_enriquecer`):

    perfil = source.fetch_perfil("ferre.tornillo")   # PerfilIG: + nombre, web, categoría, foto
    foto = source.descargar_imagen(perfil.foto_url)  # solo del CDN de Instagram (`CDN_HOSTS`)
    usuario = usuario_de_url("https://instagram.com/ferre.tornillo/")  # "" si no es un perfil

Actor: `apify/instagram-profile-scraper`, endpoint síncrono
`POST /v2/acts/apify~instagram-profile-scraper/run-sync-get-dataset-items` con
`{"usernames": [usuario]}`; devuelve un array de items. Campos usados: `username`,
`biography`, `followersCount`, `private`, `latestPosts[].displayUrl|caption|type|childPosts`; y
para `fetch_perfil` también `fullName`, `externalUrl`, `businessCategoryName`,
`profilePicUrlHD|profilePicUrl` y `latestPosts[].timestamp` (verificados el 2026-10-29 en la
página del actor; vienen hasta 12 posts). Una cuenta inexistente vuelve como array vacío o como
item con `error`.

Reglas:
- Presupuesto: `costs.allow("apify", ESTIMATE_USD)` antes; `costs.track("apify", ...)` después
  de toda respuesta 2xx (aunque el perfil no exista o sea privado: Apify igual cobra).
- El token va solo en el header `Authorization`; nunca en mensajes ni logs.
- Descargar imágenes es un GET al CDN de Instagram: no pasa por `core.costs`.
"""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx
from django.conf import settings

from core import costs
from core.contracts import types as ct
from core.contracts.ports import (
    BudgetExceeded,
    InstagramError,
    InstagramNotFound,
    InstagramPrivate,
    InvalidInstagramUsername,
    normalize_instagram_username,
)

try:  # Pillow viene en requirements.txt (lo pide fpdf2): re-codifica a JPEG; sin él se guardan los bytes crudos.
    from PIL import Image as _Image
except ImportError:  # pragma: no cover - depende del entorno
    _Image = None

logger = logging.getLogger(__name__)

__all__ = ["ApifyInstagramSource", "InstagramNotConfigured", "ESTIMATE_USD", "RUN_SYNC_URL", "usuario_de_url"]

PROVIDER = "apify"
ACTOR = "apify~instagram-profile-scraper"
RUN_SYNC_URL = f"https://api.apify.com/v2/acts/{ACTOR}/run-sync-get-dataset-items"

# Costo por perfil, para `allow` y para `track` (Apify no devuelve el costo en la respuesta
# síncrona). Verificado el 2026-10-29 en `pricingInfos` de
# `GET https://api.apify.com/v2/acts/apify~instagram-profile-scraper` (pay-per-event, vigente desde
# 2026-02-17): evento `profile` USD 0,0026 en el plan Free y no hay cobro de arranque (el add-on
# `about-account`, USD 0,007, no se pide). Se usa 0,003 por las dudas. Antes era 0,01: con el
# Instagram automático (~70 perfiles por semana) ese sobrecosto se comía el tope de Apify (leads-ig).
ESTIMATE_USD = 0.003

FETCH_TIMEOUT_S = 120.0
IMAGE_TIMEOUT_S = 15.0
MAX_POSTS = 9
MAX_DOWNLOAD_BYTES = 5 * 1024 * 1024  # más que esto se descarta
MAX_RAW_BYTES = int(3.5 * 1024 * 1024)  # sin Pillow, solo pasan imágenes de hasta esto
MAX_SIDE_PX = 1024
ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
# Hosts de donde el Instagram automático baja imágenes (CDN de Instagram/Meta, solo https). Las URLs
# vienen de la respuesta de Apify: sin esta lista, una respuesta rara haría pedir cualquier URL.
CDN_HOSTS = ("cdninstagram.com", "fbcdn.net")


class InstagramNotConfigured(InstagramError):
    """Falta `APIFY_TOKEN`: no se hace ninguna request."""


@dataclass
class PerfilIG:
    """Perfil con lo que hace falta para validarlo contra el lead y mostrarlo en el panel (leads-ig).
    No es contrato de `core/`: lo usan `ig_match` e `ig_enriquecer`, dentro de `apps.leads`."""

    usuario: str
    nombre: str = ""  # `fullName`
    bio: str = ""  # `biography`
    web: str = ""  # `externalUrl`
    categoria: str = ""  # `businessCategoryName`
    seguidores: int | None = None
    foto_url: str = ""  # `profilePicUrlHD` o `profilePicUrl`
    posts: list[str] = field(default_factory=list)  # imágenes de los posts, del más nuevo al más viejo
    privada: bool = False


# --- Links a perfiles (leads-ig) -------------------------------------------------

IG_HOSTS = frozenset({"instagram.com", "www.instagram.com", "m.instagram.com", "instagr.am", "www.instagr.am"})
# Primer tramo de rutas de Instagram que no son un perfil (posts, reels, historias, login...).
RUTAS_NO_PERFIL = frozenset({
    "p", "reel", "reels", "tv", "stories", "explore", "accounts", "direct", "about", "developer",
    "legal", "web", "popular", "emails", "challenge", "privacy", "terms", "session", "oauth", "api",
    "static", "s", "ar", "lite", "nametag", "directory", "topics", "locations", "tags", "_u", "_n",
    "graphql", "share", "invites", "download", "press", "jobs", "blog",
})
# Pestañas de un perfil (`instagram.com/<usuario>/reels/`): siguen siendo ese perfil.
PESTANAS_PERFIL = frozenset({"reels", "tagged", "guides", "channel", "feed"})


def usuario_de_url(url: str | None) -> str:
    """Usuario de un link a un **perfil** de Instagram (`instagram.com/<usuario>/`, con o sin
    esquema, `www.`/`m.`, query o fragmento), normalizado; `""` si no es un perfil: posts
    (`/p/...`, `/reel/...`, `/<usuario>/p/...`), historias, explore, login, otro host
    (`l.instagram.com` redirige afuera) o un usuario inválido. No hace requests."""
    text = (url or "").strip()
    if not text:
        return ""
    if "://" not in text:
        text = "https://" + text.lstrip("/")
    try:
        parts = urlsplit(text)
        host = (parts.hostname or "").lower()
    except ValueError:
        return ""
    if parts.scheme.lower() not in ("http", "https") or host not in IG_HOSTS:
        return ""
    tramos = [t for t in parts.path.split("/") if t]
    if not tramos or tramos[0].lower() in RUTAS_NO_PERFIL:
        return ""
    if len(tramos) > 2 or (len(tramos) == 2 and tramos[1].lower() not in PESTANAS_PERFIL):
        return ""
    try:
        return normalize_instagram_username(tramos[0])
    except InvalidInstagramUsername:
        return ""


def imagen_permitida(url: str | None) -> bool:
    """La URL es https, del CDN de Instagram (`CDN_HOSTS`) y sin puerto raro."""
    try:
        partes = urlsplit(str(url or "").strip())
        host = (partes.hostname or "").lower()
        puerto = partes.port
    except ValueError:
        return False
    return (
        partes.scheme == "https"
        and puerto in (None, 443)
        and any(host == h or host.endswith("." + h) for h in CDN_HOSTS)
    )


def _first_image(post: dict[str, Any]) -> str:
    """Imagen del post: `displayUrl` (también es la portada de videos); en un carrusel
    sin portada, la de su primer hijo."""
    url = post.get("displayUrl")
    if isinstance(url, str) and url:
        return url
    for child in post.get("childPosts") or []:
        child_url = child.get("displayUrl") if isinstance(child, dict) else None
        if isinstance(child_url, str) and child_url:
            return child_url
    return ""


class ApifyInstagramSource:
    """`InstagramSource` con Apify. `http` se inyecta en tests (o se usa respx)."""

    def __init__(self, api_token: str | None = None, *, http: httpx.Client | None = None) -> None:
        self.api_token = api_token if api_token is not None else getattr(settings, "APIFY_TOKEN", "")
        self.http = http or httpx.Client(timeout=FETCH_TIMEOUT_S)

    def fetch(self, usuario: str) -> ct.InstagramProfile:
        return self._correr(usuario, self._parse)

    def fetch_perfil(self, usuario: str) -> PerfilIG:
        """Como `fetch` (mismo request, costo y excepciones), con nombre, web, categoría, foto de
        perfil y los posts del más nuevo al más viejo: lo que usa el Instagram automático (leads-ig)."""
        return self._correr(usuario, self._parse_perfil)

    def _correr(self, usuario: str, parse):
        usuario = normalize_instagram_username(usuario)
        if not self.api_token:
            logger.error("Instagram: falta APIFY_TOKEN; no se hace la request")
            raise InstagramNotConfigured("falta APIFY_TOKEN en .env")
        if not costs.allow(PROVIDER, ESTIMATE_USD):
            logger.warning("Instagram: core.costs.allow() negó la corrida (techo del mes)")
            raise BudgetExceeded("presupuesto del mes agotado (core.costs)")
        # Si el request llegó a Apify, el actor corre y se cobra aunque después falle algo (un 408
        # del run-sync, un JSON roto, un timeout nuestro): se registra el costo en todos esos casos.
        # Solo un error de conexión (no llegó) no se registra.
        status, posts_n = "error", 0
        try:
            try:
                response = self.http.post(
                    RUN_SYNC_URL,
                    headers={"Authorization": f"Bearer {self.api_token}"},
                    json={"usernames": [usuario]},
                    timeout=FETCH_TIMEOUT_S,
                )
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                status = "sin_conexion"
                raise InstagramError(f"Apify: error de red ({type(exc).__name__})") from None
            except httpx.HTTPError as exc:
                # No se incluye `exc`: podría arrastrar la URL/headers.
                status = "sin_respuesta"
                raise InstagramError(f"Apify: error de red ({type(exc).__name__})") from None
            if response.status_code >= 400:
                status = f"http_{response.status_code}"
                raise InstagramError(f"Apify respondió {response.status_code}")
            try:
                items = response.json()
            except ValueError:
                status = "json_invalido"
                raise InstagramError("Apify: respuesta no es JSON") from None
            profile = parse(usuario, items)
            status, posts_n = "ok", len(profile.posts)
            return profile
        except InstagramNotFound:
            status = "not_found"
            raise
        except InstagramPrivate:
            status = "private"
            raise
        finally:
            if status != "sin_conexion":
                costs.track(PROVIDER, "instagram_profile", ESTIMATE_USD, usuario=usuario, posts=posts_n, status=status)

    @staticmethod
    def _item(usuario: str, items: Any) -> dict[str, Any]:
        if not isinstance(items, list):
            raise InstagramError("Apify: respuesta inesperada")
        raw = next((i for i in items if isinstance(i, dict) and not i.get("error") and i.get("username")), None)
        if raw is None:
            raise InstagramNotFound(f"no existe @{usuario}")
        if raw.get("private") or raw.get("isPrivate"):
            raise InstagramPrivate(f"@{usuario} es una cuenta privada")
        return raw

    @classmethod
    def _parse_perfil(cls, usuario: str, items: Any) -> PerfilIG:
        raw = cls._item(usuario, items)
        posts = [p for p in raw.get("latestPosts") or [] if isinstance(p, dict)]
        # Instagram pone primero los posts fijados aunque sean viejos: acá, del más nuevo al más viejo
        # (fecha ISO; sin fecha, al final).
        posts.sort(key=lambda p: str(p.get("timestamp") or ""), reverse=True)
        imagenes = [url for url in map(_first_image, posts) if url][:MAX_POSTS]
        followers = raw.get("followersCount")
        return PerfilIG(
            usuario=usuario,
            nombre=str(raw.get("fullName") or ""),
            bio=str(raw.get("biography") or ""),
            web=str(raw.get("externalUrl") or ""),
            categoria=str(raw.get("businessCategoryName") or ""),
            seguidores=int(followers) if isinstance(followers, (int, float)) else None,
            foto_url=str(raw.get("profilePicUrlHD") or raw.get("profilePicUrl") or ""),
            posts=imagenes,
        )

    @classmethod
    def _parse(cls, usuario: str, items: Any) -> ct.InstagramProfile:
        raw = cls._item(usuario, items)
        posts: list[ct.InstagramPost] = []
        for post in raw.get("latestPosts") or []:
            if not isinstance(post, dict):
                continue
            url = _first_image(post)
            if not url:
                continue
            posts.append(ct.InstagramPost(imagen_url=url, caption=str(post.get("caption") or "")))
            if len(posts) >= MAX_POSTS:
                break
        followers = raw.get("followersCount")
        return ct.InstagramProfile(
            usuario=usuario,
            bio=str(raw.get("biography") or ""),
            seguidores=int(followers) if isinstance(followers, (int, float)) else None,
            posts=posts,
        )

    def download_images(self, profile: ct.InstagramProfile, max_images: int = 9) -> list[bytes]:
        out: list[bytes] = []
        for post in profile.posts:
            if len(out) >= max_images:
                break
            data = self._download(post.imagen_url)
            if data:
                out.append(data)
        return out

    def descargar_imagen(self, url: str) -> bytes | None:
        """Una imagen del CDN de Instagram (`imagen_permitida`), en streaming, con tope de bytes y sin
        seguir redirecciones; `None` si es de otro host o falla (leads-ig)."""
        if not imagen_permitida(url):
            logger.info("Instagram: imagen fuera del CDN de Instagram; no se baja")
            return None
        return self._download(url)

    def _download(self, url: str) -> bytes | None:
        """La imagen, o `None`. Se lee en streaming y se corta al pasar `MAX_DOWNLOAD_BYTES`
        (antes se bajaba entera a memoria y recién después se miraba el tamaño)."""
        try:
            with self.http.stream("GET", url, timeout=IMAGE_TIMEOUT_S) as response:
                ctype = response.headers.get("content-type", "").split(";")[0].strip().lower()
                declared = response.headers.get("content-length", "")
                if response.status_code != 200 or ctype not in ALLOWED_TYPES:
                    return None
                if declared.isdigit() and int(declared) > MAX_DOWNLOAD_BYTES:
                    return None
                buf = bytearray()
                for chunk in response.iter_bytes():
                    buf += chunk
                    if len(buf) > MAX_DOWNLOAD_BYTES:
                        return None
        except httpx.HTTPError:
            logger.info("Instagram: no se pudo bajar una imagen")
            return None
        content = bytes(buf)
        if not content:
            return None
        if _Image is None:
            return content if len(content) <= MAX_RAW_BYTES else None
        try:
            with _Image.open(io.BytesIO(content)) as img:
                img = img.convert("RGB")
                img.thumbnail((MAX_SIDE_PX, MAX_SIDE_PX))
                buf = io.BytesIO()
                img.save(buf, "JPEG", quality=85)
                return buf.getvalue()
        except Exception:  # noqa: BLE001 - imagen corrupta: se saltea
            logger.info("Instagram: imagen ilegible; se saltea")
            return None
