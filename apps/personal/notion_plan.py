"""`WorkPlanWriter` sobre Notion (base "Planes"), solo creación (9.P1).

`NotionWorkPlanWriter.publish(titulo, markdown, propiedades=None) -> url` crea una página
en la `NotionSource` llamada "Planes" (se carga desde el admin) con el Markdown convertido a
bloques de Notion. La creación manda los primeros 100 bloques; el resto va con
`PATCH /v1/blocks/{page_id}/children` en tandas de 100, y eso solo se permite para páginas
que este mismo cliente acaba de crear (`PlanNotionClient`): sigue sin poder editar ni borrar
nada ajeno.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from django.conf import settings

from .models import NotionSource
from .notion_write import (
    RICH_TEXT_MAX,
    CreateOnlyNotionClient,
    ForbiddenNotionCall,
    NotionNotConfigured,
    NotionWriteError,
    _chunks,
    _norm,
    _title_prop,
)

log = logging.getLogger(__name__)

SOURCE_NAME = "Planes"
BATCH = 100  # hijos por request (límite de Notion)
RICH_PARTS_MAX = 100  # objetos de texto por bloque (límite de Notion: si no, 400)

# --- cliente con la lista blanca ampliada --------------------------------------------------

_CHILDREN = re.compile(r"^/v1/blocks/([0-9a-f-]{32,36})/children$")


def _canon(page_id: str) -> str:
    return page_id.replace("-", "").lower()


class PlanNotionClient(CreateOnlyNotionClient):
    """Lo del cliente de 4.P3 + agregar hijos a las páginas que este cliente creó."""

    def __init__(self, token: str, http=None) -> None:
        super().__init__(token, http)
        self._created: set[str] = set()

    def _permitted(self, method: str, path: str) -> bool:
        if super()._permitted(method, path):
            return True
        m = _CHILDREN.match(path)
        return method == "PATCH" and bool(m) and _canon(m.group(1)) in self._created

    def create_page(self, body: dict) -> dict:
        page = super().create_page(body)
        if page.get("id"):
            self._created.add(_canon(page["id"]))
        return page

    def append_children(self, page_id: str, children: list[dict]) -> dict:
        return self._send("PATCH", f"/v1/blocks/{page_id}/children", {"children": children})


# --- Markdown -> bloques --------------------------------------------------------------------

_LANGUAGES = {
    "py": "python", "python": "python", "js": "javascript", "javascript": "javascript",
    "ts": "typescript", "typescript": "typescript", "jsx": "javascript", "tsx": "typescript",
    "sh": "shell", "bash": "bash", "zsh": "shell", "shell": "shell", "console": "shell",
    "yml": "yaml", "yaml": "yaml", "json": "json", "html": "html", "css": "css", "sql": "sql",
    "md": "markdown", "markdown": "markdown", "java": "java", "c": "c", "cpp": "c++", "c++": "c++",
    "cs": "c#", "csharp": "c#", "go": "go", "rust": "rust", "rs": "rust", "php": "php",
    "ruby": "ruby", "rb": "ruby", "diff": "diff", "docker": "docker", "dockerfile": "docker",
    "xml": "xml", "toml": "toml", "text": "plain text", "txt": "plain text",
}

_FENCE = re.compile(r"^\s*```\s*([\w+#-]*)\s*$")
_HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
_TODO = re.compile(r"^\s*[-*+]\s+\[([ xX])\]\s+(.*)$")
_BULLET = re.compile(r"^\s*[-*+]\s+(.*)$")
_NUMBERED = re.compile(r"^\s*\d+[.)]\s+(.*)$")
_INLINE = re.compile(r"\*\*(.+?)\*\*|`([^`\n]+)`")


def map_language(fence: str) -> str:
    """Lenguaje del fence → uno válido de Notion; lo desconocido es "plain text"."""
    return _LANGUAGES.get((fence or "").strip().casefold(), "plain text")


def _rich(text: str, **annotations: bool) -> list[dict]:
    parts = _chunks(text)
    if annotations:
        for p in parts:
            p["annotations"] = dict(annotations)
    return parts


def inline_rich_text(text: str) -> list[dict]:
    """`**negrita**` y `` `code` `` → anotaciones; el resto, texto plano (partido en ≤ 2000)."""
    out: list[dict] = []
    pos = 0
    for m in _INLINE.finditer(text):
        out += _rich(text[pos : m.start()])
        if m.group(1) is not None:
            out += _rich(m.group(1), bold=True)
        else:
            out += _rich(m.group(2), code=True)
        pos = m.end()
    out += _rich(text[pos:])
    return out


def _cap(rich: list[dict]) -> list[dict]:
    """A lo sumo `RICH_PARTS_MAX` objetos de texto; lo que sobra se corta con «…»."""
    if len(rich) <= RICH_PARTS_MAX:
        return rich
    rich = rich[:RICH_PARTS_MAX]
    last = rich[-1]["text"]
    last["content"] = last["content"][: RICH_TEXT_MAX - 1] + "…"
    return rich


def _block(kind: str, rich: list[dict], **extra: Any) -> dict:
    return {"object": "block", "type": kind, kind: {"rich_text": _cap(rich), **extra}}


def markdown_to_blocks(markdown: str) -> list[dict]:
    blocks: list[dict] = []
    para: list[str] = []
    lines = (markdown or "").replace("\r\n", "\n").split("\n")

    def flush() -> None:
        if para:
            blocks.append(_block("paragraph", inline_rich_text("\n".join(para))))
            para.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        fence = _FENCE.match(line)
        if fence:
            flush()
            code: list[str] = []
            while i < len(lines) and not _FENCE.match(lines[i]):
                code.append(lines[i])
                i += 1
            i += 1  # cierre del fence (si falta, se terminó el texto)
            blocks.append(_block("code", _chunks("\n".join(code)), language=map_language(fence.group(1))))
            continue
        if not line.strip():
            flush()
            continue
        if m := _HEADING.match(line):
            flush()
            level = min(len(m.group(1)), 3)
            blocks.append(_block(f"heading_{level}", inline_rich_text(m.group(2))))
        elif m := _TODO.match(line):
            flush()
            blocks.append(_block("to_do", inline_rich_text(m.group(2)), checked=m.group(1) != " "))
        elif m := _BULLET.match(line):
            flush()
            blocks.append(_block("bulleted_list_item", inline_rich_text(m.group(1))))
        elif m := _NUMBERED.match(line):
            flush()
            blocks.append(_block("numbered_list_item", inline_rich_text(m.group(1))))
        else:
            para.append(line.strip())
    flush()
    return blocks


# --- propiedades -----------------------------------------------------------------------------


def _property_value(kind: str, value: str) -> dict | None:
    if kind == "select":
        return {"select": {"name": value[:100]}}
    if kind == "rich_text":
        return {"rich_text": _chunks(value)}
    if kind == "email":
        return {"email": value}
    if kind == "phone_number":
        return {"phone_number": value}
    if kind == "url":
        return {"url": value}
    return None  # tipos no soportados: se saltean


def build_properties(source: NotionSource, schema: dict, titulo: str, propiedades: dict[str, Any] | None) -> dict:
    schema_props = schema.get("properties") or {}
    title_name = _title_prop(schema, source)
    properties: dict[str, Any] = {title_name: {"title": _chunks(titulo)}}
    by_key = {_norm(name): name for name in schema_props}
    for key, raw in (propiedades or {}).items():
        name = by_key.get(_norm(str(key)))
        if name is None or name == title_name or raw is None or not str(raw).strip():
            if name is None:
                log.info("Planes: la base no tiene la propiedad %r; se omite", key)
            continue
        value = _property_value((schema_props[name] or {}).get("type", ""), str(raw).strip())
        if value is None:
            log.info("Planes: la propiedad %r es de un tipo no soportado; se omite", name)
            continue
        properties[name] = value
    return properties


# --- writer ----------------------------------------------------------------------------------


class NotionWorkPlanWriter:
    """`WorkPlanWriter`: publica el plan como página nueva en la base "Planes"."""

    def __init__(self, client: PlanNotionClient | None = None) -> None:
        self._client = client

    def client(self) -> PlanNotionClient:
        if self._client is None:
            token = settings.NOTION_TOKEN
            if not token:
                raise NotionNotConfigured("Falta NOTION_TOKEN: no puedo escribir en Notion.")
            self._client = PlanNotionClient(token)
        return self._client

    @staticmethod
    def source() -> NotionSource:
        # No exige `activo` (es para leer la base en el brief) ni `escribible` (lo de 4.P3).
        source = next((s for s in NotionSource.objects.all() if _norm(s.nombre) == _norm(SOURCE_NAME)), None)
        if source is None:
            raise NotionNotConfigured(
                f'No hay una fuente de Notion llamada "{SOURCE_NAME}": creala en el admin (Fuentes de Notion) '
                "con el id de la base de planes."
            )
        if not source.database_id:
            raise NotionNotConfigured(
                f'La fuente "{source.nombre}" no tiene id de Notion: cargalo en el admin (Fuentes de Notion).'
            )
        return source

    def publish(self, titulo: str, markdown: str, *, propiedades: dict[str, Any] | None = None) -> str:
        titulo = (titulo or "").strip()
        if not titulo:
            raise ValueError("El título del plan no puede estar vacío.")
        source = self.source()
        client = self.client()
        schema = client.retrieve_database(source.database_id)
        blocks = markdown_to_blocks(markdown)
        body: dict[str, Any] = {
            "parent": {"database_id": source.database_id},
            "properties": build_properties(source, schema, titulo, propiedades),
        }
        if blocks:
            body["children"] = blocks[:BATCH]
        page = client.create_page(body)
        url = page.get("url", "")
        for start in range(BATCH, len(blocks), BATCH):
            try:
                client.append_children(page["id"], blocks[start : start + BATCH])
            except (NotionWriteError, ForbiddenNotionCall) as exc:
                raise NotionWriteError(f"La página se creó pero quedó incompleta ({url}): {exc}") from exc
        log.info("Notion: plan publicado %s (%d bloques)", page.get("id"), len(blocks))
        return url
