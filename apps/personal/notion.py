"""Lectura de las bases de Notion de "Mi Vida - Jarvis" (4.P1).

Usa `notion-client==2.5.0`, que habla la API `Notion-Version: 2022-06-28` con
`POST /v1/databases/{id}/query` (todavía no usa "data sources"; esa versión de la
API sigue soportada). Todo HTTP pasa por httpx, así que los tests lo mockean con respx.

Cada fuente se consulta una vez por día y queda en la caché de Django 10 minutos;
`clear_cache()` la invalida (la llama el admin al guardar y la tiene que llamar 4.P3
después de escribir).
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.cache import cache

from core.contracts import Item

from .models import NotionSource

log = logging.getLogger(__name__)

CORDOBA = ZoneInfo("America/Argentina/Cordoba")
CACHE_TTL = 10 * 60
CACHE_PREFIX = "personal:notion"
GEN_KEY = f"{CACHE_PREFIX}:gen"
LOOKBACK_DAYS = 31  # rangos que empezaron hasta un mes atrás y siguen abiertos
HORIZON_DAYS = 7
PAGE_SIZE = 100
MAX_PAGES = 20


@dataclass
class Entry:
    """Página ya parseada: el `Item` más el rango de días locales que ocupa."""

    item: Item
    start_day: date
    end_day: date
    end: datetime  # fin del rango (== inicio si no es rango)
    end_all_day: bool


# --- caché ----------------------------------------------------------------------


def _generation() -> int:
    gen = cache.get(GEN_KEY)
    if gen is None:
        cache.add(GEN_KEY, 1, None)
        gen = cache.get(GEN_KEY) or 1
    return int(gen)


def clear_cache() -> None:
    """Invalida todo lo leído de Notion (sube la generación que va en cada clave)."""
    try:
        cache.incr(GEN_KEY)
    except ValueError:
        cache.set(GEN_KEY, 2, None)


def _cache_key(source: NotionSource, day: date) -> str:
    mapping = "|".join(
        [source.database_id, source.prop_titulo, source.prop_fecha, source.prop_estado, source.estados_hechos]
    )
    digest = hashlib.sha1(mapping.encode()).hexdigest()[:12]
    return f"{CACHE_PREFIX}:{_generation()}:{source.pk}:{digest}:{day.isoformat()}"


# --- cliente --------------------------------------------------------------------


def make_client(token: str | None = None) -> Any | None:
    token = settings.NOTION_TOKEN if token is None else token
    if not token:
        return None
    from notion_client import Client

    return Client(auth=token, timeout_ms=15_000)


def query_all(client: Any, database_id: str, **body: Any) -> list[dict]:
    """Todas las páginas del query, siguiendo `has_more` / `next_cursor`."""
    pages: list[dict] = []
    cursor: str | None = None
    for _ in range(MAX_PAGES):
        kwargs = dict(body, page_size=PAGE_SIZE)
        if cursor:
            kwargs["start_cursor"] = cursor
        resp = client.databases.query(database_id=database_id, **kwargs)
        pages.extend(resp.get("results", []))
        cursor = resp.get("next_cursor")
        if not resp.get("has_more") or not cursor:
            break
    else:
        log.warning("Notion: la base %s tiene más de %d páginas en la ventana; corto", database_id, MAX_PAGES)
    return pages


def date_filter(prop_fecha: str, today: date) -> dict:
    """Filtro de Notion: fecha no vacía, desde hace un mes (rangos abiertos) hasta hoy+7."""
    return {
        "and": [
            {"property": prop_fecha, "date": {"on_or_after": (today - timedelta(days=LOOKBACK_DAYS)).isoformat()}},
            {"property": prop_fecha, "date": {"on_or_before": (today + timedelta(days=HORIZON_DAYS)).isoformat()}},
        ]
    }


# --- parseo de páginas ----------------------------------------------------------


def parse_notion_date(value: str | None, tz: ZoneInfo = CORDOBA) -> tuple[datetime, bool] | None:
    """`"2026-10-01"` → (00:00 Córdoba, todo el día); `"2026-10-01T15:00:00.000-03:00"` → (aware, False).
    Un datetime sin offset se toma como hora de Córdoba."""
    if not value:
        return None
    if len(value) == 10:
        return datetime.combine(date.fromisoformat(value), time(0), tz), True
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt, False


def _plain(rich: list[dict] | None) -> str:
    return "".join(r.get("plain_text", "") for r in rich or []).strip()


def _title(props: dict, name: str) -> str:
    prop = props.get(name)
    if not prop or prop.get("type") != "title":
        prop = next((p for p in props.values() if p.get("type") == "title"), None)
    return _plain(prop.get("title")) if prop else ""


def _date_value(props: dict, name: str) -> dict | None:
    prop = props.get(name)
    if not prop:
        return None
    if prop.get("type") == "date":
        return prop.get("date")
    if prop.get("type") == "formula" and (prop.get("formula") or {}).get("type") == "date":
        return prop["formula"].get("date")
    return None


def _estado(props: dict, name: str) -> tuple[str, bool | None]:
    """(texto del estado, checkbox) — checkbox es None si la propiedad no es checkbox."""
    prop = props.get(name) if name else None
    if not prop:
        return "", None
    kind = prop.get("type")
    if kind in ("status", "select"):
        return ((prop.get(kind) or {}).get("name") or ""), None
    if kind == "checkbox":
        checked = bool(prop.get("checkbox"))
        return ("Hecho" if checked else ""), checked
    if kind == "formula":
        f = prop.get("formula") or {}
        if f.get("type") == "boolean":
            return ("Hecho" if f.get("boolean") else ""), bool(f.get("boolean"))
        return str(f.get(f.get("type"), "") or ""), None
    if kind == "rich_text":
        return _plain(prop.get("rich_text")), None
    return "", None


def parse_page(page: dict, source: NotionSource, tz: ZoneInfo = CORDOBA) -> Entry | None:
    """Página → `Entry`; None si no tiene fecha, está archivada o está terminada."""
    if page.get("archived") or page.get("in_trash"):
        return None
    props = page.get("properties") or {}
    raw = _date_value(props, source.prop_fecha)
    start = parse_notion_date((raw or {}).get("start"), tz)
    if not start:
        return None
    end = parse_notion_date(raw.get("end"), tz) or start
    estado, checked = _estado(props, source.prop_estado)
    if checked or (estado and estado.casefold() in source.estados_hechos_set()):
        return None
    fecha, todo_el_dia = start
    item = Item(
        titulo=_title(props, source.prop_titulo) or "(sin título)",
        base=source.nombre,
        fecha=fecha,
        todo_el_dia=todo_el_dia,
        estado=estado,
        url=page.get("url", ""),
        id=page.get("id", ""),
    )
    start_day = fecha.astimezone(tz).date()
    end_day = max(end[0].astimezone(tz).date(), start_day)
    return Entry(item=item, start_day=start_day, end_day=end_day, end=end[0], end_all_day=end[1])


# --- lectura con caché ----------------------------------------------------------


def active_sources() -> list[NotionSource]:
    return list(NotionSource.objects.filter(activo=True).exclude(database_id="").order_by("orden", "nombre"))


class PersonalReadError(RuntimeError):
    """No se pudo leer una fuente del contexto personal (Notion o Google Calendar).

    Distingue "falló" de "vacío": `today_items`/`week_deadlines` la levantan y el brief
    unificado (`apps.bot.unified._safe`) la convierte en "⚠️ No pude leer…"."""


def source_entries(client: Any, source: NotionSource, today: date, tz: ZoneInfo = CORDOBA) -> list[Entry]:
    """Entradas no terminadas de `source` en la ventana de hoy (cacheadas 10 min).

    Si Notion falla se loguea y se levanta `PersonalReadError`; no se cachea (el próximo mensaje reintenta).
    """
    key = _cache_key(source, today)
    cached = cache.get(key)
    if cached is not None:
        return cached
    try:
        pages = query_all(client, source.database_id, filter=date_filter(source.prop_fecha, today))
    except Exception as exc:  # APIResponseError, RequestTimeoutError, httpx.HTTPError...
        log.exception("Notion: no pude leer la base %s (%s)", source.nombre, source.database_id)
        raise PersonalReadError(f"no pude leer Notion ({source.nombre})") from exc
    entries = [e for e in (parse_page(p, source, tz) for p in pages) if e is not None]
    cache.set(key, entries, CACHE_TTL)
    return entries
