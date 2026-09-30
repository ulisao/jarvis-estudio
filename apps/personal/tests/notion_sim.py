"""Notion simulado con estado sobre respx para los tests de 4.P3.

Parte de las respuestas grabadas de `fixtures/notion/` (armadas a mano con el formato
real de la API 2022-06-28: `GET /v1/databases/{id}`, `POST /v1/pages`,
`POST /v1/databases/{id}/query`). Las páginas creadas con `POST /v1/pages` aparecen
en los `query` siguientes de su base, así lo escrito se ve en `today_items`.
`assert_all_mocked=True`: cualquier otra llamada (editar, archivar, borrar) revienta.
"""

from __future__ import annotations

import copy
import itertools
import json
import re
from pathlib import Path

import httpx
import respx

FIX = Path(__file__).parent / "fixtures" / "notion"
API = "https://api.notion.com/v1"
DB_ACA = "0a1b2c3d4e5f60718293a4b5c6d7e8f9"
DB_COM = "1b2c3d4e5f60718293a4b5c6d7e8f90a"
DB_TRA = "2c3d4e5f60718293a4b5c6d7e8f90a1b"
DB_IDEAS = "3d4e5f60718293a4b5c6d7e8f90a1b2c"
SCHEMAS = {DB_ACA: "database_academico", DB_COM: "database_compromisos", DB_IDEAS: "database_ideas"}


def load(name: str) -> dict:
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


def _dashed(hex32: str) -> str:
    return f"{hex32[:8]}-{hex32[8:12]}-{hex32[12:16]}-{hex32[16:20]}-{hex32[20:]}"


def _rich(parts: list[dict]) -> list[dict]:
    out = []
    for p in parts:
        content = p["text"]["content"]
        out.append({
            "type": "text",
            "text": {"content": content, "link": None},
            "annotations": {"bold": False, "italic": False, "strikethrough": False, "underline": False,
                            "code": False, "color": "default"},
            "plain_text": content,
            "href": None,
        })
    return out


class NotionSim:
    """Router respx con schema de bases, creación de páginas y query con estado."""

    def __init__(self, schemas: dict[str, str] | None = None) -> None:
        self.schemas = dict(SCHEMAS if schemas is None else schemas)
        self.pages: dict[str, list[dict]] = {}
        self.created: list[dict] = []  # bodies de POST /v1/pages
        self.children: dict[str, list[dict]] = {}
        self._ids = itertools.count(1)
        self.router = respx.mock(assert_all_called=False, assert_all_mocked=True)
        self.retrieve = self.router.get(url__regex=rf"^{API}/databases/(?P<db>[0-9a-f]{{32}})$").mock(side_effect=self._retrieve)
        self.create = self.router.post(f"{API}/pages").mock(side_effect=self._create)
        self.query = self.router.post(url__regex=rf"^{API}/databases/(?P<db>[0-9a-f]{{32}})/query$").mock(side_effect=self._query)

    def __enter__(self) -> "NotionSim":
        self.router.__enter__()
        return self

    def __exit__(self, exc_type, *exc) -> None:
        self.router.stop(clear=False, reset=False, quiet=exc_type is not None)

    # --- handlers ---------------------------------------------------------------

    def _retrieve(self, request: httpx.Request, db: str) -> httpx.Response:
        if db not in self.schemas:
            return httpx.Response(404, json=load("error_not_found_404"))
        return httpx.Response(200, json=load(self.schemas[db]))

    def _create(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        db = body["parent"]["database_id"]
        if db not in self.schemas:
            return httpx.Response(404, json=load("error_not_found_404"))
        schema = load(self.schemas[db])["properties"]
        props: dict[str, dict] = {}
        for name, spec in schema.items():
            kind = spec["type"]
            value = body["properties"].get(name)
            if kind == "title":
                props[name] = {"id": spec["id"], "type": "title", "title": _rich((value or {}).get("title", []))}
            elif kind == "date":
                d = (value or {}).get("date")
                props[name] = {"id": spec["id"], "type": "date",
                               "date": None if d is None else {"start": d["start"], "end": d.get("end"), "time_zone": None}}
            elif kind == "status":
                first = spec["status"]["options"][0]
                props[name] = {"id": spec["id"], "type": "status", "status": dict(first)}
            elif kind == "select":
                props[name] = {"id": spec["id"], "type": "select", "select": None}
            elif kind == "rich_text":
                props[name] = {"id": spec["id"], "type": "rich_text", "rich_text": []}
        unknown = set(body["properties"]) - set(schema)
        if unknown:
            err = load("error_validation_400")
            err["message"] = f"{sorted(unknown)[0]} is not a property that exists."
            return httpx.Response(400, json=err)
        page = copy.deepcopy(load("page_created"))
        n = next(self._ids)
        page_id = f"0000c0ff-ee00-4000-8000-{n:012d}"
        title = "".join(p["plain_text"] for p in next(v["title"] for v in props.values() if v["type"] == "title"))
        page.update(
            id=page_id,
            parent={"type": "database_id", "database_id": _dashed(db)},
            properties=props,
            url=f"https://www.notion.so/{re.sub(r'[^A-Za-z0-9]+', '-', title).strip('-')}-{page_id.replace('-', '')}",
        )
        self.pages.setdefault(db, []).append(page)
        self.created.append(body)
        self.children[page_id] = body.get("children", [])
        return httpx.Response(200, json=page)

    def _query(self, request: httpx.Request, db: str) -> httpx.Response:
        return httpx.Response(200, json={
            "object": "list", "results": copy.deepcopy(self.pages.get(db, [])), "next_cursor": None,
            "has_more": False, "type": "page_or_database", "page_or_database": {},
        })

    # --- para asertar -------------------------------------------------------------

    def requests(self) -> list[tuple[str, str]]:
        return [(c.request.method, c.request.url.path) for c in self.router.calls]
