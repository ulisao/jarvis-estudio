"""`CalendarPort` real sobre Google Calendar (4.P2).

HTTP directo con httpx (sin librerías de Google): OAuth 2.0 en
`https://oauth2.googleapis.com/token` y Calendar API v3 en
`https://www.googleapis.com/calendar/v3`. Los tests lo mockean con respx.

- `is_available(dt)`: fuera de la franja (`CALENDAR_SLOTS`) → False. Dentro, libre
  si `[dt, dt + 15 min)` no pisa ningún bloque ocupado de `freeBusy`. Se pide un
  solo `freeBusy` por ventana grande (el día local de `dt` + 15 días) y se guarda en
  memoria del proceso `BUSY_TTL` segundos, así `check_availability` (que recorre de a
  30 min hasta 14 días) hace una sola request.
- Si no hay credencial o Google falla, `is_available` cae a la franja sola (log
  warning) para no romper la voz; el fallo también se cachea `FAIL_TTL` segundos.
- `events_for_day(day)`: eventos del día como `Item`s (base "Calendario"), cacheados 10 min
  (`clear_events_cache()` los invalida); levanta `CalendarError` si Google no responde.
- `create_event` sin credencial o con error de Google levanta `CalendarError`.

Settings (con `getattr(settings, ...)` y si no `os.environ`):
`GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_CALENDAR_ID`
(default `primary`), `GOOGLE_TOKEN_KEY` (obligatoria en prod con Google Calendar; en dev, si
falta, se deriva de `SECRET_KEY`), `CALENDAR_SLOTS` (default `1-5 18:00-21:00`).
"""

from __future__ import annotations

import base64
import copy
import hashlib
import hmac
import logging
import os
import re
import secrets
import threading
import time as _time
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

import httpx
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from core.contracts import Item, ensure_aware

log = logging.getLogger(__name__)

CORDOBA = ZoneInfo("America/Argentina/Cordoba")
TZ_NAME = "America/Argentina/Cordoba"

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/calendar/v3"
SCOPES = (
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/calendar.freebusy",
    # Drive (2026-12): entrega semanal de marketing y carpeta de videos crudos (apps.marketing.drive).
    # `drive` entero porque los videos los sube Ulises desde el celular (drive.file no los vería).
    "https://www.googleapis.com/auth/drive",
)
DEFAULT_REDIRECT_URI = "http://127.0.0.1:8765"
DEFAULT_SLOTS = "1-5 18:00-21:00"

CHECK_MINUTES = 15  # duración que se chequea libre (= CALLBACK_MINUTES de 2.V2)
WINDOW_DAYS = 15  # ventana de cada freeBusy (check_availability busca 14 días)
BUSY_TTL = 120  # segundos que vale un freeBusy
FAIL_TTL = 60  # segundos sin reintentar después de un fallo
EXPIRY_MARGIN = timedelta(seconds=60)
HTTP_TIMEOUT = 10.0
EVENTS_TTL = 10 * 60  # caché de los eventos del día, como la de Notion
CALENDAR_BASE = "Calendario"
CACHE_PREFIX = "personal:gcal"
GEN_KEY = f"{CACHE_PREFIX}:gen"


class CalendarError(RuntimeError):
    """Google Calendar no disponible (sin credencial, token revocado o error HTTP)."""


class NotAuthorized(CalendarError):
    """No hay credencial (o no se puede descifrar): correr `manage.py google_calendar_auth`."""


# --- settings -------------------------------------------------------------------


def setting(name: str, default: str = "") -> str:
    value = getattr(settings, name, None)
    if value in (None, ""):
        value = os.environ.get(name, "")
    return value if value not in (None, "") else default


def client_config() -> tuple[str, str]:
    cid, secret = setting("GOOGLE_OAUTH_CLIENT_ID"), setting("GOOGLE_OAUTH_CLIENT_SECRET")
    if not cid or not secret:
        raise CalendarError("faltan GOOGLE_OAUTH_CLIENT_ID / GOOGLE_OAUTH_CLIENT_SECRET")
    return cid, secret


def calendar_id() -> str:
    return setting("GOOGLE_CALENDAR_ID", "primary")


# --- franja ---------------------------------------------------------------------


@dataclass(frozen=True)
class Slot:
    weekdays: frozenset[int]  # 0 = lunes … 6 = domingo (datetime.weekday())
    start: time
    end: time

    def contains(self, local: datetime) -> bool:
        return local.weekday() in self.weekdays and self.start <= local.time() < self.end


_SLOT_RE = re.compile(r"^\s*([1-7](?:\s*-\s*[1-7])?(?:\s*,\s*[1-7](?:\s*-\s*[1-7])?)*)\s+"
                      r"(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})\s*$")


def parse_slots(spec: str) -> list[Slot]:
    """`"1-5 18:00-21:00; 6 10:00-12:00"` → franjas. Días ISO: 1 = lunes … 7 = domingo.

    Varias franjas separadas por `;`. `ValueError` si algo no se entiende."""
    slots = []
    for part in [p for p in (spec or "").split(";") if p.strip()]:
        m = _SLOT_RE.match(part)
        if not m:
            raise ValueError(f"franja inválida: {part!r} (ej. '1-5 18:00-21:00')")
        days: set[int] = set()
        for chunk in m.group(1).split(","):
            a, _, b = chunk.partition("-")
            lo, hi = int(a), int(b or a)
            if lo > hi:
                raise ValueError(f"rango de días invertido: {chunk!r}")
            days.update(d - 1 for d in range(lo, hi + 1))
        start = time(int(m.group(2)), int(m.group(3)))
        end = time(int(m.group(4)), int(m.group(5))) if m.group(4) != "24" else time.max
        if start >= end:
            raise ValueError(f"la franja termina antes de empezar: {part!r}")
        slots.append(Slot(frozenset(days), start, end))
    if not slots:
        raise ValueError("CALENDAR_SLOTS vacío")
    return slots


def configured_slots() -> list[Slot]:
    spec = setting("CALENDAR_SLOTS", DEFAULT_SLOTS)
    try:
        return parse_slots(spec)
    except ValueError:
        log.error("CALENDAR_SLOTS inválido (%r): uso %r", spec, DEFAULT_SLOTS)
        return parse_slots(DEFAULT_SLOTS)


# --- cifrado --------------------------------------------------------------------


def _fernet() -> Fernet:
    secret = setting("GOOGLE_TOKEN_KEY") or settings.SECRET_KEY
    if not secret:
        raise CalendarError("sin GOOGLE_TOKEN_KEY ni SECRET_KEY no se pueden cifrar los tokens")
    key = hashlib.sha256(b"jarvis-google-token:" + secret.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken:
        raise NotAuthorized(
            "no se puede descifrar el token de Google (¿cambió GOOGLE_TOKEN_KEY/SECRET_KEY?): "
            "volver a correr manage.py google_calendar_auth"
        ) from None


# --- OAuth ----------------------------------------------------------------------


# El paso 1 (URL) y el 3 (canje) del comando son dos ejecuciones: el `state` y el `code_verifier`
# de PKCE quedan en la cache (Redis) hasta el canje, 15 minutos como mucho.
PENDIENTE_KEY = "gcal:oauth:pendiente"
PENDIENTE_TTL_S = 15 * 60


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def consent_url(redirect_uri: str = DEFAULT_REDIRECT_URI) -> str:
    """URL de consentimiento con `state` y PKCE (S256): un `code` interceptado o de otra sesión
    no se puede canjear sin el `code_verifier`, que nunca sale de acá."""
    cid, _ = client_config()
    verifier = secrets.token_urlsafe(64)  # 86 caracteres (PKCE: 43 a 128)
    state = secrets.token_urlsafe(24)
    cache.set(PENDIENTE_KEY, {"state": state, "verifier": verifier}, PENDIENTE_TTL_S)
    params = {
        "client_id": cid,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
        "code_challenge": _b64url(hashlib.sha256(verifier.encode()).digest()),
        "code_challenge_method": "S256",
    }
    return f"{AUTH_URL}?{urlencode(params, quote_via=quote)}"


def _token_request(data: dict[str, str]) -> dict[str, Any]:
    cid, secret = client_config()
    try:
        resp = httpx.post(TOKEN_URL, data={**data, "client_id": cid, "client_secret": secret}, timeout=HTTP_TIMEOUT)
    except httpx.HTTPError as exc:
        raise CalendarError(f"no se pudo hablar con Google OAuth: {exc}") from exc
    body = _json(resp)
    if resp.status_code != 200 or "access_token" not in body:
        err = body.get("error", resp.status_code)
        desc = body.get("error_description", "")
        if err == "invalid_grant":
            raise NotAuthorized(f"Google rechazó el token (invalid_grant: {desc}); volver a autorizar")
        raise CalendarError(f"error de Google OAuth: {err} {desc}".strip())
    return body


def _save_tokens(body: dict[str, Any], refresh_token: str | None = None):
    from .models import GoogleCredential

    cred = GoogleCredential.objects.filter(pk=1).first() or GoogleCredential(pk=1)
    if refresh_token:
        cred.refresh_token_enc = encrypt(refresh_token)
    cred.access_token_enc = encrypt(body["access_token"])
    cred.expires_at = timezone.now() + timedelta(seconds=int(body.get("expires_in", 3600)))
    if body.get("scope"):
        cred.scopes = body["scope"]
    cred.save()
    return cred


def exchange_code(code: str, redirect_uri: str = DEFAULT_REDIRECT_URI, *, state: str | None = None):
    """Cambia el `code` del consentimiento por tokens y guarda la credencial (cifrada). Exige la
    autorización en curso de `consent_url` (su `code_verifier`); si vino la URL entera, su `state`
    tiene que ser el de ese pedido."""
    pendiente = cache.get(PENDIENTE_KEY)
    if not pendiente:
        raise CalendarError(
            "no hay una autorización en curso (o pasaron más de 15 minutos): "
            "volvé a correr manage.py google_calendar_auth para sacar una URL nueva"
        )
    if state is not None and not hmac.compare_digest(state, pendiente["state"]):
        raise CalendarError("el state de la URL no es el de este pedido: volvé a empezar desde la URL nueva")
    body = _token_request(
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "code_verifier": pendiente["verifier"],
        }
    )
    cache.delete(PENDIENTE_KEY)
    refresh = body.get("refresh_token")
    if not refresh:
        raise CalendarError(
            "Google no devolvió refresh_token: revocá el acceso en "
            "https://myaccount.google.com/permissions y volvé a autorizar"
        )
    return _save_tokens(body, refresh_token=refresh)


def access_token(force_refresh: bool = False) -> str:
    """Access token vigente; lo renueva con el refresh token si vence en menos de 1 min."""
    from .models import GoogleCredential

    cred = GoogleCredential.objects.filter(pk=1).first()
    if cred is None or not cred.refresh_token_enc:
        raise NotAuthorized("Google Calendar sin autorizar: correr manage.py google_calendar_auth")
    if (
        not force_refresh
        and cred.access_token_enc
        and cred.expires_at
        and cred.expires_at - EXPIRY_MARGIN > timezone.now()
    ):
        return decrypt(cred.access_token_enc)
    body = _token_request({"grant_type": "refresh_token", "refresh_token": decrypt(cred.refresh_token_enc)})
    _save_tokens(body, refresh_token=body.get("refresh_token"))  # Google a veces rota el refresh token
    return body["access_token"]


def _json(resp: httpx.Response) -> dict[str, Any]:
    try:
        data = resp.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _api(method: str, path: str, *, payload: dict[str, Any] | None = None, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Request autenticado a Calendar v3; ante un 401 renueva el token y reintenta una vez."""
    token = access_token()
    for attempt in range(2):
        try:
            resp = httpx.request(
                method,
                f"{API}{path}",
                json=payload,
                params=params,
                headers={"Authorization": f"Bearer {token}"},
                timeout=HTTP_TIMEOUT,
            )
        except httpx.HTTPError as exc:
            raise CalendarError(f"no se pudo hablar con Google Calendar: {exc}") from exc
        if resp.status_code == 401 and attempt == 0:
            token = access_token(force_refresh=True)
            continue
        body = _json(resp)
        if resp.status_code >= 400:
            err = body.get("error") if isinstance(body.get("error"), dict) else {}
            raise CalendarError(f"Google Calendar {resp.status_code}: {err.get('message', resp.text[:200])}")
        return body
    raise CalendarError("Google Calendar 401 después de renovar el token")  # pragma: no cover


def api_post(path: str, payload: dict[str, Any]) -> dict[str, Any]:
    """POST autenticado a Calendar v3."""
    return _api("POST", path, payload=payload)


def api_get(path: str, params: dict[str, Any]) -> dict[str, Any]:
    """GET autenticado a Calendar v3."""
    return _api("GET", path, params=params)


def _parse_dt(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def free_busy(time_min: datetime, time_max: datetime, cal_id: str | None = None) -> list[tuple[datetime, datetime]]:
    """Bloques ocupados `[inicio, fin)` del calendario entre `time_min` y `time_max`."""
    cal_id = cal_id or calendar_id()
    body = api_post(
        "/freeBusy",
        {
            "timeMin": time_min.isoformat(),
            "timeMax": time_max.isoformat(),
            "timeZone": TZ_NAME,
            "items": [{"id": cal_id}],
        },
    )
    entry = (body.get("calendars") or {}).get(cal_id)
    if entry is None:
        raise CalendarError(f"freeBusy no devolvió el calendario {cal_id!r}")
    if entry.get("errors"):
        reasons = ", ".join(str(e.get("reason")) for e in entry["errors"])
        raise CalendarError(f"freeBusy con errores para {cal_id!r}: {reasons}")
    return [(_parse_dt(b["start"]), _parse_dt(b["end"])) for b in entry.get("busy", [])]


def list_events(time_min: datetime, time_max: datetime, cal_id: str | None = None) -> list[dict[str, Any]]:
    """Eventos (recurrentes expandidos, sin cancelados) que pisan `[time_min, time_max)`."""
    cal_id = cal_id or calendar_id()
    out: list[dict[str, Any]] = []
    params: dict[str, Any] = {
        "timeMin": time_min.isoformat(),
        "timeMax": time_max.isoformat(),
        "timeZone": TZ_NAME,
        "singleEvents": "true",
        "orderBy": "startTime",
        "maxResults": 100,
    }
    for _ in range(10):  # tope de páginas: un día no tiene tantos eventos
        body = api_get(f"/calendars/{quote(cal_id, safe='')}/events", params)
        out.extend(e for e in body.get("items", []) if e.get("status") != "cancelled")
        token = body.get("nextPageToken")
        if not token:
            break
        params = {**params, "pageToken": token}
    return out


def event_to_item(event: dict[str, Any]) -> Item | None:
    """Evento de Calendar v3 → `Item` (base "Calendario"). None si no tiene inicio legible."""
    start = event.get("start") or {}
    try:
        if start.get("date"):
            fecha = datetime.combine(date.fromisoformat(start["date"]), time.min, CORDOBA)
            all_day = True
        elif start.get("dateTime"):
            fecha, all_day = _parse_dt(start["dateTime"]).astimezone(CORDOBA), False
        else:
            return None
    except ValueError:
        return None
    return Item(
        titulo=(event.get("summary") or "").strip() or "(sin título)",
        base=CALENDAR_BASE,
        fecha=fecha,
        todo_el_dia=all_day,
        estado=str(event.get("status") or ""),
        notas=(event.get("description") or "").strip(),
        url=str(event.get("htmlLink") or ""),
        id=f"gcal:{event.get('id', '')}",
    )


def _cache_key(cal_id: str, day: date) -> str:
    return f"{CACHE_PREFIX}:{_generation()}:{cal_id}:{day.isoformat()}"


def _generation() -> int:
    gen = cache.get(GEN_KEY)
    if gen is None:
        cache.add(GEN_KEY, 1, None)
        gen = cache.get(GEN_KEY) or 1
    return gen


def clear_events_cache() -> None:
    try:
        cache.incr(GEN_KEY)
    except ValueError:
        cache.set(GEN_KEY, 2, None)


def events_for_day(day: date) -> list[Item]:
    """Items del calendario que pisan el día local `day` (Córdoba), cacheados `EVENTS_TTL`.

    Levanta `CalendarError` (sin credencial, Google caído...); un fallo no se cachea."""
    cal_id = calendar_id()
    key = _cache_key(cal_id, day)
    cached = cache.get(key)
    if cached is not None:
        return copy.deepcopy(cached)
    start = datetime.combine(day, time.min, CORDOBA)
    items = [i for e in list_events(start, start + timedelta(days=1), cal_id) if (i := event_to_item(e))]
    cache.set(key, items, EVENTS_TTL)
    return copy.deepcopy(items)


# --- CalendarPort ---------------------------------------------------------------


@dataclass
class _Busy:
    start: datetime
    end: datetime
    blocks: list[tuple[datetime, datetime]] | None  # None = falló Google
    fetched: float


class GoogleCalendar:
    """`CalendarPort` sobre Google Calendar. `JARVIS_PORTS["calendar"] = "apps.personal.calendar.GoogleCalendar"`."""

    def __init__(self) -> None:
        self._busy: _Busy | None = None
        self._lock = threading.Lock()

    # franja
    def in_slot(self, dt: datetime) -> bool:
        local = ensure_aware(dt, "dt").astimezone(CORDOBA)
        return any(s.contains(local) for s in configured_slots())

    def clear_cache(self) -> None:
        with self._lock:
            self._busy = None

    def _blocks_for(self, dt: datetime) -> list[tuple[datetime, datetime]] | None:
        end = dt + timedelta(minutes=CHECK_MINUTES)
        now = _time.monotonic()
        with self._lock:
            b = self._busy
            if b is not None and b.start <= dt and end <= b.end:
                ttl = BUSY_TTL if b.blocks is not None else FAIL_TTL
                if now - b.fetched < ttl:
                    return b.blocks
            local = dt.astimezone(CORDOBA)
            start = local.replace(hour=0, minute=0, second=0, microsecond=0)
            stop = start + timedelta(days=WINDOW_DAYS)
            try:
                blocks: list[tuple[datetime, datetime]] | None = free_busy(start, stop)
            except CalendarError as exc:
                log.warning("Google Calendar no disponible, uso solo la franja: %s", exc)
                blocks = None
            except Exception:
                log.exception("error inesperado leyendo Google Calendar, uso solo la franja")
                blocks = None
            self._busy = _Busy(start, stop, blocks, now)
            return blocks

    def is_available(self, dt: datetime) -> bool:
        if not self.in_slot(dt):
            return False
        blocks = self._blocks_for(dt)
        if blocks is None:  # conservador para la voz: solo la franja
            return True
        end = dt + timedelta(minutes=CHECK_MINUTES)
        return not any(b_start < end and dt < b_end for b_start, b_end in blocks)

    def create_event(self, title: str, start: datetime, minutes: int = 30) -> str:
        start = ensure_aware(start, "start").astimezone(CORDOBA)
        end = start + timedelta(minutes=minutes)
        body = api_post(
            f"/calendars/{quote(calendar_id(), safe='')}/events",
            {
                "summary": title,
                "start": {"dateTime": start.isoformat(), "timeZone": TZ_NAME},
                "end": {"dateTime": end.isoformat(), "timeZone": TZ_NAME},
            },
        )
        self.clear_cache()
        event_id = body.get("id")
        if not event_id:
            raise CalendarError("Google Calendar no devolvió el id del evento")
        return str(event_id)
