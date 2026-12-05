"""Chequeo técnico de la web de un lead (1.D3).

Uso (lo que llama 1.D4, después de `places.run_search` / `refresh_place`):

    from apps.leads import webcheck

    webcheck.check_leads(leads)        # ct.Lead, modelos o ids; guarda Lead.web_check
    webcheck.check_lead(lead_id)       # uno solo; lanza LeadNotFound si no existe
    webcheck.check_website(url)        # pura: no toca la base, devuelve el dict

Nunca lanza por problemas de red: una web caída queda como `exists: true` + `error`.

Formato de `Lead.web_check` (lo lee 1.I2 para puntuar):

    Sin web:
        {"exists": false, "checked_at": "2026-09-26T05:00:00+00:00"}

    Con web:
        {
          "exists": true,
          "url": "negocio.com.ar",              # tal cual vino en Lead.web
          "final_url": "https://www.negocio.com.ar/",   # después de redirecciones (null si no respondió)
          "status": 200,                         # status HTTP final (null si no respondió)
          "https": true,                         # final_url es https
          "redirected_to_https": false,          # se pidió http:// y terminó en https://
          "viewport": true,                      # <meta name="viewport"> (señal de web mobile)
          "response_ms": 431,                    # hasta recibir headers, redirecciones incluidas (null si no respondió)
          "whatsapp_link": true,                 # link a wa.me / api.whatsapp.com / whatsapp://send
          "footer_year": 2019,                   # mayor año 1995..hoy cerca de ©/copyright o en <footer>; null si no hay
          "social_profile": null,                # "facebook" | "instagram" | ... si la "web" es un perfil de red social
          "anuncios": ["meta"],                  # píxeles de publicidad en la home: "meta" | "google_ads" | "tiktok"
                                                 # (quien ya paga anuncios tiene presupuesto para lo digital)
          "instagram": ["negocio.ok"],           # perfiles de Instagram que enlaza la home (hasta 3, en orden); si la
                                                 # "web" es un perfil de Instagram, ese usuario (leads-ig)
          "error": null,                         # null | "timeout" | "dns" | "ssl" | "connection" | "http_5xx" | "invalid_url"
          "checked_at": "2026-09-26T05:00:00+00:00"
        }

Notas:
- Un 4xx (404, 403 anti-bot) NO es `error`: queda en `status`. Con 4xx/5xx no se
  parsea el cuerpo (viewport/whatsapp_link en false, footer_year null, anuncios []).
- Solo un GET a la home, `follow_redirects` (hasta 5), timeout 8 s, 1 reintento solo en
  timeout / error de conexión / 5xx. Se leen como mucho 512 KB y todo el chequeo tiene un
  tiempo total (`DEADLINE_S`): una página que gotea un byte por vez no cuelga la prospección.
- URL sin esquema: se prueba `https://` y, si falla la conexión (no por DNS), `http://`.
- SSRF: la URL sale de Google Maps (texto de terceros). Cada conexión, redirecciones
  incluidas, resuelve el host, exige que **todas** sus IPs sean públicas y el puerto 80 o 443,
  y se conecta a la IP ya chequeada (un DNS que cambia en el medio no sirve). Lo bloqueado
  queda como `error: "invalid_url"`. `final_url` se recorta a `FINAL_URL_MAX`.
"""

from __future__ import annotations

import ipaddress
import logging
import re
import socket
import ssl
import time
from datetime import datetime
from html.parser import HTMLParser
from typing import Any, Iterable
from urllib.parse import urlsplit

import httpcore
import httpx

from core.contracts import types as ct
from core.contracts.ports import LeadNotFound

from .instagram import usuario_de_url

logger = logging.getLogger(__name__)

__all__ = [
    "USER_AGENT",
    "TIMEOUT_S",
    "MAX_BYTES",
    "check_website",
    "check_lead",
    "check_leads",
    "ip_publica",
    "make_client",
]

USER_AGENT = "JarvisEstudioBot/1.0 (+contacto: estudio de Ulises, Marcos Juarez, Cordoba)"
TIMEOUT_S = 8.0
MAX_BYTES = 512 * 1024
RETRIES = 1
MIN_YEAR = 1995
DEADLINE_S = 25.0  # todo el chequeo de una web: esquemas, reintentos y redirecciones
MAX_REDIRECTS = 5
FINAL_URL_MAX = 500
ALLOWED_PORTS = (80, 443)
MAX_HREFS = 500  # links que se miran por página
MAX_INSTAGRAM = 3  # perfiles de Instagram enlazados que se guardan

SOCIAL_HOSTS = {
    "facebook.com": "facebook",
    "fb.com": "facebook",
    "instagram.com": "instagram",
    "linktr.ee": "linktree",
    "wa.me": "whatsapp",
    "api.whatsapp.com": "whatsapp",
    "tiktok.com": "tiktok",
}

_WHATSAPP_RE = re.compile(r"wa\.me/|api\.whatsapp\.com/|web\.whatsapp\.com/send|whatsapp://send", re.I)
# Píxeles de publicidad paga en el HTML de la home (orden fijo de salida). Google Analytics solo no
# cuenta: mide visitas, no prueba que pague anuncios.
_ANUNCIOS_RES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("meta", re.compile(r"connect\.facebook\.net/[^\"' ]*/fbevents\.js|\bfbq\(\s*['\"]init['\"]|facebook\.com/tr\?id=", re.I)),
    ("google_ads", re.compile(r"googleadservices\.com|googleads\.g\.doubleclick\.net|['\"]AW-\d{6,}['\"]|[?&]id=AW-\d{6,}", re.I)),
    ("tiktok", re.compile(r"analytics\.tiktok\.com|\bttq\.load\(", re.I)),
)
_YEAR_RE = re.compile(r"(?<!\d)(19\d{2}|20\d{2})(?!\d)")
_COPYRIGHT_RE = re.compile(r"©|\(c\)|copyright|todos los derechos", re.I)
_DNS_HINTS = (
    "name or service not known",
    "nodename nor servname",
    "temporary failure in name resolution",
    "getaddrinfo",
    "no address associated",
    "name resolution",
)


# --- Parseo ---------------------------------------------------------------------


class _PageParser(HTMLParser):
    """Junta lo mínimo: meta viewport, texto visible, texto dentro de <footer> y los `href`."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.viewport = False
        self.text: list[str] = []
        self.footer_text: list[str] = []
        self.hrefs: list[str] = []
        self._footer_depth = 0
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "meta":
            if any(k == "name" and (v or "").strip().lower() == "viewport" for k, v in attrs):
                self.viewport = True
        elif tag == "a":
            href = next((v for k, v in attrs if k == "href" and v), None)
            if href and len(self.hrefs) < MAX_HREFS:
                self.hrefs.append(href)
        elif tag == "footer":
            self._footer_depth += 1
        elif tag in ("script", "style"):
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "footer" and self._footer_depth:
            self._footer_depth -= 1
        elif tag in ("script", "style") and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        self.text.append(data)
        if self._footer_depth:
            self.footer_text.append(data)


def _years(text: str, max_year: int) -> list[int]:
    return [y for y in map(int, _YEAR_RE.findall(text)) if MIN_YEAR <= y <= max_year]


def _footer_year(parser: _PageParser, max_year: int) -> int | None:
    candidates = _years(" ".join(parser.footer_text), max_year)
    text = " ".join(parser.text)
    for match in _COPYRIGHT_RE.finditer(text):
        candidates += _years(text[max(match.start() - 40, 0) : match.end() + 60], max_year)
    return max(candidates) if candidates else None


def _instagram_enlazados(hrefs: list[str]) -> list[str]:
    usuarios: list[str] = []
    for href in hrefs:
        usuario = usuario_de_url(href)
        if usuario and usuario not in usuarios:
            usuarios.append(usuario)
            if len(usuarios) >= MAX_INSTAGRAM:
                break
    return usuarios


def anuncios(html: str) -> list[str]:
    """Plataformas de publicidad paga cuyo píxel aparece en el HTML: `meta`, `google_ads`, `tiktok`."""
    return [nombre for nombre, regex in _ANUNCIOS_RES if regex.search(html or "")]


def parse_html(html: str, *, max_year: int) -> dict[str, Any]:
    """`viewport`, `whatsapp_link`, `footer_year`, `anuncios` (píxeles de publicidad) e `instagram`
    (perfiles enlazados) de un HTML (puede venir cortado)."""
    parser = _PageParser()
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # HTML muy roto: nos quedamos con lo que se llegó a leer
        logger.debug("webcheck: HTML no parseable del todo", exc_info=True)
    return {
        "viewport": parser.viewport,
        "whatsapp_link": bool(_WHATSAPP_RE.search(html)),
        "footer_year": _footer_year(parser, max_year),
        "anuncios": anuncios(html),
        "instagram": _instagram_enlazados(parser.hrefs),
    }


# --- SSRF -----------------------------------------------------------------------

_NAT64 = ipaddress.ip_network("64:ff9b::/96")


class BlockedAddress(httpcore.ConnectError):
    """La web apunta a una IP que no es pública o a un puerto que no es 80/443."""


def ip_publica(ip: str) -> bool:
    """True si `ip` es de internet: no privada, loopback, link-local, CGNAT, reservada,
    multicast ni sin especificar (también embebida en IPv6: mapeada, 6to4, Teredo o NAT64)."""
    addr = ipaddress.ip_address(ip.split("%", 1)[0])
    if addr.version == 6:
        embebida = addr.ipv4_mapped or addr.sixtofour or (addr.teredo[1] if addr.teredo else None)
        if embebida is None and addr in _NAT64:
            embebida = ipaddress.IPv4Address(int(addr) & 0xFFFFFFFF)
        addr = embebida or addr
    return addr.is_global and not addr.is_multicast


def _direccion_publica(host: str, port: int) -> str:
    """IP a la que conectarse, o `BlockedAddress`: todas las IPs del host tienen que ser públicas."""
    if port not in ALLOWED_PORTS:
        raise BlockedAddress(f"puerto {port} no permitido")
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise httpcore.ConnectError(str(exc)) from exc  # mensaje de DNS: se clasifica "dns"
    ips = [info[4][0] for info in infos]
    if not ips or not all(ip_publica(ip) for ip in ips):
        raise BlockedAddress(f"{host} resuelve a una dirección que no es pública")
    return ips[0]


class _GuardedBackend(httpcore.SyncBackend):
    """Valida cada conexión (redirecciones incluidas) y se conecta a la IP validada; el TLS
    sigue usando el hostname para SNI y el certificado."""

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        ip = _direccion_publica(host, port)
        return super().connect_tcp(ip, port, timeout=timeout, local_address=local_address, socket_options=socket_options)


class _GuardedTransport(httpx.HTTPTransport):
    def __init__(self) -> None:
        super().__init__(trust_env=False)
        # httpx 0.28 no deja pasar el network_backend: se arma el pool como en HTTPTransport, con
        # el backend que valida. Un test conecta a 127.0.0.1 por acá y espera el bloqueo.
        self._pool = httpcore.ConnectionPool(
            ssl_context=httpx.create_ssl_context(trust_env=False),
            network_backend=_GuardedBackend(),
        )


# --- HTTP -----------------------------------------------------------------------


def make_client(timeout: float = TIMEOUT_S, *, solo_publicas: bool = True) -> httpx.Client:
    """`solo_publicas=False` solo para tests con un servidor local."""
    return httpx.Client(
        timeout=timeout,
        follow_redirects=True,
        max_redirects=MAX_REDIRECTS,
        trust_env=False,
        transport=_GuardedTransport() if solo_publicas else None,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
            "Accept-Language": "es-AR,es;q=0.9",
        },
    )


def _classify(exc: Exception) -> str:
    if isinstance(exc, httpx.TimeoutException):
        return "timeout"
    if isinstance(exc, (httpx.InvalidURL, httpx.UnsupportedProtocol)):
        return "invalid_url"
    chain: list[BaseException] = []
    cur: BaseException | None = exc
    while cur is not None and len(chain) < 10:
        chain.append(cur)
        cur = cur.__cause__ or cur.__context__
    if any(isinstance(e, BlockedAddress) for e in chain):
        return "invalid_url"  # IP no pública o puerto raro: para el lead es una web inválida
    if any(isinstance(e, ssl.SSLError) for e in chain):
        return "ssl"
    message = " ".join(str(e) for e in chain).lower()
    if "ssl" in message or "certificate" in message:
        return "ssl"
    if any(hint in message for hint in _DNS_HINTS):
        return "dns"
    return "connection"


def _social(url: str) -> str | None:
    host = (urlsplit(url).hostname or "").lower()
    for domain, name in SOCIAL_HOSTS.items():
        if host == domain or host.endswith("." + domain):
            return name
    return None


def red_social(url: str) -> str | None:
    """`"instagram"`, `"whatsapp"`, `"facebook"`... si la URL (con esquema) es de una red social, o `None`."""
    try:
        return _social(url)
    except ValueError:
        return None


def _fetch(client: httpx.Client, url: str, max_bytes: int, deadline: float) -> dict[str, Any]:
    """Un GET con límite de bytes y de tiempo total. Lanza httpx.HTTPError si no hubo respuesta."""
    start = time.perf_counter()
    with client.stream("GET", url) as response:
        response_ms = int((time.perf_counter() - start) * 1000)
        body = bytearray()
        for chunk in response.iter_bytes():
            body += chunk
            if len(body) >= max_bytes:
                break
            if time.monotonic() > deadline:
                raise httpx.ReadTimeout("webcheck: se pasó el tiempo total", request=response.request)
        encoding = response.charset_encoding or "utf-8"
        try:
            html = bytes(body[:max_bytes]).decode(encoding, errors="replace")
        except LookupError:
            html = bytes(body[:max_bytes]).decode("utf-8", errors="replace")
        return {
            "status": response.status_code,
            "final_url": str(response.url)[:FINAL_URL_MAX],
            "response_ms": response_ms,
            "html": html,
        }


def _fetch_with_retry(
    client: httpx.Client, url: str, max_bytes: int, retries: int, deadline: float
) -> dict[str, Any]:
    """Devuelve el fetch o `{"error": ...}`. Reintenta timeout/conexión/5xx mientras quede tiempo."""
    result: dict[str, Any] = {}
    for attempt in range(retries + 1):
        if attempt and time.monotonic() > deadline:
            break
        try:
            result = _fetch(client, url, max_bytes, deadline)
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            error = _classify(exc)
            result = {"error": error}
            logger.info("webcheck: %s intento %s -> %s (%s)", url, attempt + 1, error, exc)
            if error in ("timeout", "connection"):
                continue
            return result
        if result["status"] >= 500:
            continue
        return result
    return result


def _candidates(url: str) -> list[str]:
    url = url.strip()
    if re.match(r"^[a-z][a-z0-9+.-]*://", url, re.I):
        return [url]
    url = url.lstrip("/")
    return [f"https://{url}", f"http://{url}"]


def check_website(
    url: str | None,
    *,
    timeout: float = TIMEOUT_S,
    retries: int = RETRIES,
    max_bytes: int = MAX_BYTES,
    client: httpx.Client | None = None,
    now: datetime | None = None,
    deadline_s: float = DEADLINE_S,
    solo_publicas: bool = True,
) -> dict[str, Any]:
    """Chequea la home de `url` y devuelve el dict de `Lead.web_check` (ver módulo).

    Pura respecto de la base. `client` se inyecta en tests (o para reusar conexiones);
    si se pasa, su timeout manda sobre `timeout` y su transporte sobre `solo_publicas`.
    """
    now = ct.ensure_aware(now, "now") or ct.utcnow()
    checked_at = now.isoformat()
    if not url or not url.strip():
        return {"exists": False, "checked_at": checked_at}

    original = url.strip()
    own_client = client is None
    client = client or make_client(timeout, solo_publicas=solo_publicas)
    deadline = time.monotonic() + deadline_s
    try:
        candidates = _candidates(original)
        fetched: dict[str, Any] = {}
        requested = candidates[0]
        for i, requested in enumerate(candidates):
            if i and time.monotonic() > deadline:
                break
            fetched = _fetch_with_retry(client, requested, max_bytes, retries, deadline)
            if "error" not in fetched or fetched["error"] in ("dns", "invalid_url"):
                break
    finally:
        if own_client:
            client.close()

    # La "web" que es un perfil de Instagram da su usuario aunque no responda (leads-ig).
    propio = usuario_de_url(original)
    result: dict[str, Any] = {
        "exists": True,
        "url": original,
        "final_url": None,
        "status": None,
        "https": False,
        "redirected_to_https": False,
        "viewport": False,
        "response_ms": None,
        "whatsapp_link": False,
        "footer_year": None,
        "anuncios": [],
        "social_profile": _social(requested),
        "instagram": [propio] if propio else [],
        "error": None,
        "checked_at": checked_at,
    }
    if "error" in fetched:
        result["error"] = fetched["error"]
        return result

    final_url = fetched["final_url"]
    final_https = urlsplit(final_url).scheme == "https"
    result.update(
        final_url=final_url,
        status=fetched["status"],
        https=final_https,
        redirected_to_https=urlsplit(requested).scheme == "http" and final_https,
        response_ms=fetched["response_ms"],
        social_profile=_social(final_url) or result["social_profile"],
    )
    propio = propio or usuario_de_url(final_url)
    if fetched["status"] >= 500:
        result["error"] = "http_5xx"
    elif fetched["status"] < 400:
        parsed = parse_html(fetched["html"], max_year=now.year)
        enlazados = parsed.pop("instagram")
        result.update(parsed)
        if not propio:  # en la página de Instagram (muro de login) no se miran los links
            result["instagram"] = enlazados
    if propio:
        result["instagram"] = [propio]
    return result


# --- Persistencia ---------------------------------------------------------------
# El contrato `LeadRepository` no tiene cómo guardar `web_check`: como es la app
# dueña del modelo, se escribe el modelo directo (ver docs/decisiones.md [1.D3]).


def _save(lead, result: dict[str, Any]) -> None:
    lead.web_check = result
    lead.save(update_fields=["web_check", "updated_at"])


def check_lead(lead_id: int, **kwargs: Any) -> dict[str, Any]:
    """Chequea la web de un lead y la guarda en `Lead.web_check`. `LeadNotFound` si no existe."""
    from .models import Lead

    try:
        lead = Lead.objects.get(pk=lead_id)
    except Lead.DoesNotExist:
        raise LeadNotFound(lead_id) from None
    result = check_website(lead.web, **kwargs)
    _save(lead, result)
    return result


def check_leads(leads: Iterable[Any], **kwargs: Any) -> dict[int, dict[str, Any]]:
    """Chequea varios leads (`ct.Lead`, modelos `Lead` o ids) reusando un cliente HTTP.

    Devuelve `{lead_id: web_check}`. Los ids que no existen se saltean (con log).
    Acepta los mismos kwargs que `check_website`.
    """
    from .models import Lead

    ids = [item if isinstance(item, int) else item.id if hasattr(item, "id") else item.pk for item in leads]
    by_id = Lead.objects.in_bulk(ids)
    out: dict[int, dict[str, Any]] = {}
    own_client = "client" not in kwargs
    if own_client:
        kwargs["client"] = make_client(kwargs.get("timeout", TIMEOUT_S), solo_publicas=kwargs.get("solo_publicas", True))
    try:
        for lead_id in ids:
            lead = by_id.get(lead_id)
            if lead is None:
                logger.warning("webcheck: lead %s no existe; se saltea", lead_id)
                continue
            result = check_website(lead.web, **kwargs)
            _save(lead, result)
            out[lead_id] = result
    finally:
        if own_client:
            kwargs["client"].close()
    return out
