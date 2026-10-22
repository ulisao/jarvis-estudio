"""Escritura en Notion, **solo creación** (4.P3).

`NotionWriter.add_item(base, titulo, fecha=None, notas=None) -> Item` crea una página en
una `NotionSource` con `escribible=True` (Ideas, Compromisos y agenda, Académico).

Todo HTTP pasa por `CreateOnlyNotionClient`, que tiene una lista blanca de
(método, path): `GET /v1/databases/{id}` (lectura, para descubrir el schema de la base)
y `POST /v1/pages` (crear). Cualquier otra cosa levanta `ForbiddenNotionCall` antes de
salir a la red: nunca se edita, archiva ni borra nada. Usa httpx directo (no
`notion-client`) para que la superficie sea exactamente esa; misma `Notion-Version`
que la lectura de 4.P1.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from datetime import date, datetime, time
from typing import Any

import httpx
from django.conf import settings

from core.contracts import Item

from . import notion
from .models import NotionSource

log = logging.getLogger(__name__)

API_BASE = "https://api.notion.com"
NOTION_VERSION = "2022-06-28"
TIMEOUT = 15.0
RICH_TEXT_MAX = 2000  # límite de Notion por objeto de texto

ALIASES = {
    "compromisos": "Compromisos y agenda",
    "compromiso": "Compromisos y agenda",
    "agenda": "Compromisos y agenda",
    "recordatorio": "Compromisos y agenda",
    "recordatorios": "Compromisos y agenda",
    "idea": "Ideas",
    "facultad": "Académico",
    "facu": "Académico",
}


class NotionWriteError(Exception):
    """Notion rechazó o no respondió la creación (HTTP, red, base no compartida...)."""


class NotionNotConfigured(NotionWriteError):
    """Falta `NOTION_TOKEN` o la base no tiene `database_id` cargado en el admin."""


class ForbiddenNotionCall(RuntimeError):
    """Se intentó una llamada fuera de la lista blanca del cliente de escritura."""


# --- cliente con lista blanca ----------------------------------------------------


class CreateOnlyNotionClient:
    """Cliente HTTP de Notion que solo sabe leer el schema de una base y crear páginas."""

    ALLOWED: tuple[tuple[str, re.Pattern[str]], ...] = (
        ("GET", re.compile(r"^/v1/databases/[0-9a-f]{32}$")),
        ("POST", re.compile(r"^/v1/pages$")),
    )

    def __init__(self, token: str, http: httpx.Client | None = None) -> None:
        self._http = http or httpx.Client(timeout=TIMEOUT)
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Notion-Version": NOTION_VERSION,
            "Content-Type": "application/json",
        }

    @classmethod
    def is_allowed(cls, method: str, path: str) -> bool:
        return any(method == m and rx.match(path) for m, rx in cls.ALLOWED)

    def _permitted(self, method: str, path: str) -> bool:
        """Gancho para subclases con una lista blanca ampliada (9.P1); acá, la lista fija."""
        return self.is_allowed(method, path)

    def _send(self, method: str, path: str, body: dict | None = None) -> dict:
        if not self._permitted(method, path):
            raise ForbiddenNotionCall(f"El cliente de escritura de Notion no permite {method} {path}")
        try:
            resp = self._http.request(method, API_BASE + path, headers=self._headers, json=body)
        except httpx.HTTPError as exc:
            raise NotionWriteError(f"Notion no respondió ({method} {path}): {exc}") from exc
        if resp.status_code >= 400:
            try:
                detail = resp.json().get("message", "")
            except ValueError:
                detail = resp.text[:200]
            raise NotionWriteError(f"Notion devolvió {resp.status_code} en {method} {path}: {detail}")
        return resp.json()

    def retrieve_database(self, database_id: str) -> dict:
        return self._send("GET", f"/v1/databases/{database_id}")

    def create_page(self, body: dict) -> dict:
        return self._send("POST", "/v1/pages", body)


# --- resolución de la base -------------------------------------------------------


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).casefold().split())


def writable_names() -> list[str]:
    return list(NotionSource.objects.filter(escribible=True).order_by("orden", "nombre").values_list("nombre", flat=True))


def resolve_source(base: str) -> NotionSource:
    """Nombre (sin distinguir mayúsculas ni tildes) o alias → `NotionSource` escribible.

    Base desconocida o no escribible → `ValueError`.
    """
    key = _norm(base)
    by_name = {_norm(s.nombre): s for s in NotionSource.objects.all()}
    source = by_name.get(key) or by_name.get(_norm(ALIASES.get(key, "")))
    names = ", ".join(writable_names())
    if source is None:
        raise ValueError(f"No conozco la base de Notion {base!r}. Puedo escribir en: {names}.")
    if not source.escribible:
        raise ValueError(f"La base {source.nombre!r} es solo de lectura. Puedo escribir en: {names}.")
    return source


# --- armado de la página ------------------------------------------------------------


def _is_all_day(fecha: date | datetime, tz) -> bool:
    """Un `date`, o un datetime a las 00:00 locales (así devuelve 4.P1 lo de todo el día)."""
    if not isinstance(fecha, datetime):
        return True
    return fecha.astimezone(tz).time() == time(0)


def date_start(fecha: date | datetime, tz=notion.CORDOBA) -> tuple[str, datetime, bool]:
    """→ (`date.start` para Notion, fecha aware para el `Item`, todo_el_dia)."""
    if isinstance(fecha, datetime):
        if fecha.tzinfo is None or fecha.tzinfo.utcoffset(fecha) is None:
            raise ValueError(f"fecha tiene que ser aware (con zona horaria): {fecha!r}")
        local = fecha.astimezone(tz)
        if _is_all_day(fecha, tz):
            return local.date().isoformat(), datetime.combine(local.date(), time(0), tz), True
        return local.isoformat(timespec="seconds"), fecha, False
    return fecha.isoformat(), datetime.combine(fecha, time(0), tz), True


def _chunks(text: str) -> list[dict]:
    return [
        {"type": "text", "text": {"content": text[i : i + RICH_TEXT_MAX]}}
        for i in range(0, len(text), RICH_TEXT_MAX)
    ]


def _title_prop(schema: dict, source: NotionSource) -> str:
    props = schema.get("properties") or {}
    if (props.get(source.prop_titulo) or {}).get("type") == "title":
        return source.prop_titulo
    return next((name for name, p in props.items() if p.get("type") == "title"), source.prop_titulo)


def _date_prop(schema: dict, source: NotionSource) -> str | None:
    props = schema.get("properties") or {}
    return source.prop_fecha if (props.get(source.prop_fecha) or {}).get("type") == "date" else None


def build_page(
    source: NotionSource, schema: dict, titulo: str, fecha: date | datetime | None, notas: str | None, tz=notion.CORDOBA
) -> tuple[dict, datetime | None, bool]:
    """Body de `POST /v1/pages`: título, fecha (si viene) y notas como párrafo.

    No toca la propiedad de estado (queda el default de Notion). Si la base no tiene una
    propiedad de fecha, la fecha va como primera línea de las notas.
    """
    properties: dict[str, Any] = {_title_prop(schema, source): {"title": _chunks(titulo)}}
    item_fecha, todo_el_dia = None, False
    lines = []
    if fecha is not None:
        start, item_fecha, todo_el_dia = date_start(fecha, tz)
        prop = _date_prop(schema, source)
        if prop:
            properties[prop] = {"date": {"start": start}}
        else:
            log.warning("Notion: la base %s no tiene la propiedad de fecha %r; va en las notas", source.nombre, source.prop_fecha)
            lines.append(f"Fecha: {start}")
    if notas and notas.strip():
        lines.append(notas.strip())
    body: dict[str, Any] = {"parent": {"database_id": source.database_id}, "properties": properties}
    if lines:
        body["children"] = [
            {"object": "block", "type": "paragraph", "paragraph": {"rich_text": _chunks("\n".join(lines))}}
        ]
    return body, item_fecha, todo_el_dia


# --- writer ---------------------------------------------------------------------------


class NotionWriter:
    """`PersonalWriter` sobre Notion. Solo crea páginas; después vacía la caché de lectura."""

    def __init__(self, client: CreateOnlyNotionClient | None = None, tz=notion.CORDOBA) -> None:
        self._client = client
        self.tz = tz

    def client(self) -> CreateOnlyNotionClient:
        if self._client is None:
            token = settings.NOTION_TOKEN
            if not token:
                raise NotionNotConfigured("Falta NOTION_TOKEN: no puedo escribir en Notion.")
            self._client = CreateOnlyNotionClient(token)
        return self._client

    def add_item(
        self, base: str, titulo: str, fecha: datetime | None = None, notas: str | None = None
    ) -> Item:
        titulo = (titulo or "").strip()
        if not titulo:
            raise ValueError("El título no puede estar vacío.")
        source = resolve_source(base)
        if not source.database_id:
            raise NotionNotConfigured(
                f"La base {source.nombre!r} no tiene id de Notion: cargalo en el admin (Fuentes de Notion)."
            )
        client = self.client()
        schema = client.retrieve_database(source.database_id)
        body, item_fecha, todo_el_dia = build_page(source, schema, titulo, fecha, notas, self.tz)
        page = client.create_page(body)
        notion.clear_cache()
        log.info("Notion: creada la página %s en %s", page.get("id"), source.nombre)
        return Item(
            titulo=titulo,
            base=source.nombre,
            fecha=item_fecha,
            todo_el_dia=todo_el_dia,
            notas=(notas or "").strip(),
            url=page.get("url", ""),
            id=page.get("id", ""),
        )
