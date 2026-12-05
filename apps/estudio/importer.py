"""Importador de Notion a `apps.estudio` (11.E3). **Solo lectura** en Notion.

Usa `apps.personal.notion` (`make_client`, `query_all`) para las bases y `GET
/v1/blocks/{id}/children` para el contenido de las páginas de Planes. Lo importado se identifica
por `notion_page_id` (el id de la página sin guiones): una página que ya está en la base se
cuenta como "ya existía" y no se toca, así lo que se edite en el panel no se pisa al re-importar.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Callable

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.consultas.models import Consulta
from apps.personal import notion
from apps.personal.notion_write import _norm

from . import models as m

log = logging.getLogger(__name__)

MAX_BLOCK_PAGES = 20
MAX_DEPTH = 3  # niveles de hijos que se bajan en el contenido de un plan
UTC_SUFFIX = "+00:00"


# --- lectura de propiedades ----------------------------------------------------------


def _plain(rich: list[dict] | None) -> str:
    return "".join(r.get("plain_text", "") for r in rich or []).strip()


class Props:
    """Propiedades de una página, buscadas sin distinguir mayúsculas ni tildes."""

    def __init__(self, page: dict) -> None:
        self.page = page
        self._by_name = {_norm(k): v for k, v in (page.get("properties") or {}).items()}

    def get(self, *names: str) -> dict | None:
        for name in names:
            prop = self._by_name.get(_norm(name))
            if prop is not None:
                return prop
        return None

    def text(self, *names: str) -> str:
        prop = self.get(*names)
        if not prop:
            return ""
        kind = prop.get("type")
        if kind in ("title", "rich_text"):
            return _plain(prop.get(kind))
        if kind in ("select", "status"):
            return ((prop.get(kind) or {}).get("name") or "").strip()
        if kind in ("url", "email", "phone_number"):
            return (prop.get(kind) or "").strip()
        if kind == "number":
            return "" if prop.get("number") is None else str(prop["number"])
        if kind == "date":
            return ((prop.get("date") or {}).get("start") or "").strip()
        return ""

    def title(self, *names: str) -> str:
        text = self.text(*names)
        if text:
            return text
        prop = next((p for p in self._by_name.values() if p.get("type") == "title"), None)
        return _plain(prop.get("title")) if prop else ""

    def number(self, *names: str) -> float | None:
        prop = self.get(*names)
        return prop.get("number") if prop and prop.get("type") == "number" else None

    def checkbox(self, *names: str) -> bool:
        prop = self.get(*names)
        return bool(prop and prop.get("type") == "checkbox" and prop.get("checkbox"))

    def date(self, *names: str) -> tuple[datetime, bool] | None:
        """(inicio aware en Córdoba o UTC, todo el día) o None si no hay fecha."""
        return notion.parse_notion_date(self.text(*names)) if self._is_date(names) else None

    def _is_date(self, names: tuple[str, ...]) -> bool:
        prop = self.get(*names)
        return bool(prop and prop.get("type") == "date")

    def created(self) -> datetime | None:
        value = self.page.get("created_time")
        if not value:
            return None
        return datetime.fromisoformat(value.replace("Z", UTC_SUFFIX))


def _choice(value: str, choices: type, aliases: dict[str, str] | None = None, default: str = "") -> str:
    """Valor de Notion → valor del `TextChoices` (por alias, por valor o por etiqueta)."""
    key = _norm(value)
    if not key:
        return default
    if aliases and key in aliases:
        return aliases[key]
    for val, label in choices.choices:
        if key in (_norm(val), _norm(str(label))):
            return val
    return default


def _local_date(dt: datetime) -> date:
    return dt.astimezone(notion.CORDOBA).date()


# --- mapeo por base -------------------------------------------------------------------

TAREA_ESTADOS = {
    "not started": "pendiente", "sin empezar": "pendiente",
    "in progress": "en_curso",
    "done": "hecha", "hecho": "hecha", "completado": "hecha",
}
PROYECTO_ESTADOS = {
    "not started": "idea", "in progress": "activo", "active": "activo", "paused": "pausado",
    "on hold": "pausado", "done": "hecho", "completado": "hecho",
}


def build_tarea(p: Props) -> dict | None:
    data: dict[str, Any] = {
        "titulo": p.title("Tarea") or "(sin título)",
        "fecha": None,
        "hora": None,
        "estado": _choice(p.text("Estado"), m.Tarea.Estado, TAREA_ESTADOS, m.Tarea.Estado.PENDIENTE),
        "lugar": p.text("Lugar"),
        "notas": p.text("Notas"),
    }
    when = p.date("Fecha")
    if when:
        dt, all_day = when
        data["fecha"] = _local_date(dt)
        data["hora"] = None if all_day else dt.astimezone(notion.CORDOBA).time()
    return data


def build_compromiso(p: Props) -> dict | None:
    when = p.date("Fecha")
    if not when:
        return None  # sin fecha no hay compromiso
    dt, all_day = when
    return {"titulo": p.title("Evento") or "(sin título)", "inicio": dt, "todo_el_dia": all_day}


def build_idea(p: Props) -> dict | None:
    return {
        "titulo": p.title("Idea") or "(sin título)",
        "notas": p.text("Notas"),
        "etiqueta": p.text("Area", "Etiqueta"),
    }


def build_proyecto(p: Props) -> dict | None:
    return {
        "nombre": p.title("Proyecto") or "(sin título)",
        "area": p.text("Area", "Área"),
        "estado": _choice(p.text("Estado"), m.Proyecto.Estado, PROYECTO_ESTADOS, m.Proyecto.Estado.IDEA),
        "proximo_paso": p.text("Proximo paso", "Próximo paso"),
        "notas": p.text("Notas"),
    }


def build_contacto(p: Props) -> dict | None:
    when = p.date("Cumpleanos", "Cumpleaños")
    return {
        "nombre": p.title("Nombre") or "(sin título)",
        "relacion": p.text("Relacion", "Relación"),
        "cumpleanos": _local_date(when[0]) if when else None,
        "notas": p.text("Notas"),
    }


def build_movimiento(p: Props) -> dict | None:
    tipo = _choice(p.text("Tipo"), m.Movimiento.Tipo)
    monto = p.number("Monto")
    if not tipo or monto is None:
        return None
    when = p.date("Fecha")
    dia = _local_date(when[0]) if when else (_local_date(p.created()) if p.created() else None)
    if dia is None:
        return None
    return {
        "concepto": p.title("Concepto") or "(sin título)",
        "tipo": tipo,
        "monto": abs(Decimal(str(monto))).quantize(Decimal("0.01")),
        "moneda": m.Movimiento.Moneda.ARS,
        "categoria": p.text("Categoria", "Categoría"),
        "fecha": dia,
    }


PLAN_PROPS = ("Nombre", "Negocio", "Contacto", "Necesidad", "Canal", "Instagram")


def build_plan(p: Props) -> dict | None:
    estado = _choice(p.text("Estado"), m.PlanTrabajo.Estado, default=m.PlanTrabajo.Estado.NUEVO)
    props = {name: p.text(name) for name in PLAN_PROPS if p.text(name)}
    props["Estado"] = estado
    consulta = None
    if props.get("Nombre"):
        consulta = Consulta.objects.filter(nombre=props["Nombre"], negocio=props.get("Negocio", "")).first()
    return {"titulo": p.title("Plan") or "(sin título)", "estado": estado, "propiedades": props, "consulta": consulta}


def build_pieza(p: Props) -> dict | None:
    when = p.date("Fecha")
    C = m.PiezaContenido
    return {
        "idea": p.title("Idea") or "(sin título)",
        "estado": _choice(p.text("Estado"), C.Estado, default=C.Estado.IDEA),
        "pilar": _choice(p.text("Pilar"), C.Pilar),
        "formato": _choice(p.text("Formato"), C.Formato),
        "semana": _choice(p.text("Semana"), C.Semana),
        "objetivo": _choice(p.text("Objetivo"), C.Objetivo),
        "rubro": p.text("Rubro"),
        "fecha": _local_date(when[0]) if when else None,
        "texto": p.text("Texto"),
        "cta": p.text("CTA"),
        "es_demo": p.checkbox("Es demo"),
        "link": p.text("Link"),
        "resultado": p.text("Resultado"),
    }


@dataclass(frozen=True)
class Spec:
    base: str  # nombre de la base en `NOTION_IMPORT_DBS`
    model: Any
    build: Callable[[Props], dict | None]
    created_field: str = ""  # campo auto_now_add que se pisa con el `created_time` de Notion
    with_content: bool = False  # el contenido de la página va a `markdown`


SPECS: list[Spec] = [
    Spec("Trabajo", m.Tarea, build_tarea, "creada"),
    Spec("Compromisos y agenda", m.Compromiso, build_compromiso),
    Spec("Ideas", m.Idea, build_idea, "creada"),
    Spec("Proyectos personales", m.Proyecto, build_proyecto),
    Spec("Contactos", m.Contacto, build_contacto),
    Spec("Finanzas", m.Movimiento, build_movimiento),
    Spec("Planes", m.PlanTrabajo, build_plan, "creado", with_content=True),
    Spec("Contenido", m.PiezaContenido, build_pieza),
]


def find_specs(only: list[str] | None) -> list[Spec]:
    """Specs pedidas con `--solo` (nombre completo o primera palabra, sin mayúsculas ni tildes)."""
    if not only:
        return list(SPECS)
    chosen: list[Spec] = []
    for name in only:
        key = _norm(name)
        spec = next((s for s in SPECS if key in (_norm(s.base), _norm(s.base).split()[0])), None)
        if spec is None:
            valid = ", ".join(s.base for s in SPECS)
            raise ValueError(f"No conozco la base {name!r}. Opciones: {valid}.")
        if spec not in chosen:
            chosen.append(spec)
    return chosen


# --- contenido de la página (bloques → markdown) -----------------------------------------


def _rich_md(rich: list[dict] | None) -> str:
    out = []
    for seg in rich or []:
        text = seg.get("plain_text", "")
        if not text.strip():
            out.append(text)
            continue
        core = text.strip()
        lead, trail = text[: len(text) - len(text.lstrip())], text[len(text.rstrip()) :]
        ann = seg.get("annotations") or {}
        if ann.get("code"):
            core = f"`{core}`"
        if ann.get("bold"):
            core = f"**{core}**"
        if ann.get("italic"):
            core = f"*{core}*"
        if seg.get("href"):
            core = f"[{core}]({seg['href']})"
        out.append(lead + core + trail)
    return "".join(out).strip()


def blocks_to_markdown(
    blocks: list[dict], children: Callable[[dict], list[dict]], depth: int = 0
) -> str:
    """Bloques de Notion → markdown. `children(bloque)` devuelve los hijos (solo se llama si
    `has_children`). Los tipos sin texto (imágenes, subpáginas...) se saltean."""
    sep = "\n\n" if depth == 0 else "\n"
    pad = "  " * depth
    parts: list[str] = []
    for b in blocks:
        kind = b.get("type", "")
        data = b.get(kind) or {}
        text = _rich_md(data.get("rich_text"))
        if kind == "code":
            lang = data.get("language", "")
            lang = "" if lang == "plain text" else lang
            line = f"{pad}```{lang}\n{_plain(data.get('rich_text'))}\n{pad}```"
        elif kind == "divider":
            line = f"{pad}---"
        elif not text:
            continue
        elif kind.startswith("heading_"):
            line = f"{pad}{'#' * int(kind[-1])} {text}"
        elif kind == "bulleted_list_item" or kind == "toggle":
            line = f"{pad}- {text}"
        elif kind == "numbered_list_item":
            line = f"{pad}1. {text}"
        elif kind == "to_do":
            line = f"{pad}- [{'x' if data.get('checked') else ' '}] {text}"
        elif kind in ("quote", "callout"):
            line = f"{pad}> {text}"
        elif kind == "paragraph":
            line = f"{pad}{text}"
        else:
            continue
        if b.get("has_children") and depth < MAX_DEPTH and kind not in ("code", "divider"):
            nested = blocks_to_markdown(children(b), children, depth + 1)
            if nested:
                line += "\n" + nested
        parts.append(line)
    return sep.join(parts)


def fetch_children(client: Any, block_id: str) -> list[dict]:
    """Hijos directos de un bloque o página (GET, paginado)."""
    out: list[dict] = []
    cursor: str | None = None
    for _ in range(MAX_BLOCK_PAGES):
        kwargs: dict[str, Any] = {"block_id": block_id, "page_size": notion.PAGE_SIZE}
        if cursor:
            kwargs["start_cursor"] = cursor
        resp = client.blocks.children.list(**kwargs)
        out.extend(resp.get("results", []))
        cursor = resp.get("next_cursor")
        if not resp.get("has_more") or not cursor:
            break
    return out


def page_markdown(client: Any, page_id: str) -> str:
    return blocks_to_markdown(fetch_children(client, page_id), lambda b: fetch_children(client, b["id"]))


# --- importación -------------------------------------------------------------------------


@dataclass
class Result:
    leidas: int = 0
    creadas: int = 0
    existian: int = 0
    omitidas: int = 0
    avisos: list[str] = field(default_factory=list)

    def line(self, base: str) -> str:
        return (
            f"{base}: {self.leidas} leídas, {self.creadas} creadas, "
            f"{self.existian} ya existían, {self.omitidas} omitidas"
        )


def page_key(page: dict) -> str:
    return (page.get("id") or "").replace("-", "").lower()


def _referencia(data: dict) -> str:
    for campo in ("titulo", "nombre", "concepto", "idea"):
        if data.get(campo):
            return str(data[campo])[:60]
    return "(sin título)"


def _ajustar_largos(model: Any, data: dict, ref: str, avisos: list[str]) -> None:
    """Recorta los textos al `max_length` de su columna: en Postgres uno más largo tira toda la
    base (va en una transacción). Deja un aviso por cada recorte."""
    for campo, valor in list(data.items()):
        try:
            field_ = model._meta.get_field(campo)
        except Exception:
            continue
        largo = getattr(field_, "max_length", None)
        if largo and isinstance(valor, str) and len(valor) > largo:
            data[campo] = valor[:largo]
            avisos.append(f"«{ref}»: {campo} recortado a {largo} caracteres")


def _errores(model: Any, key: str, data: dict) -> str:
    """Lo que el modelo no aceptaría (`full_clean`), o "" si la fila está bien."""
    try:
        model(notion_page_id=key, **data).full_clean(validate_unique=False)
    except ValidationError as exc:
        return "; ".join(f"{campo}: {' '.join(msgs)}" for campo, msgs in exc.message_dict.items())
    return ""


def import_base(client: Any, spec: Spec, database_id: str, dry_run: bool = False) -> Result:
    pages = notion.query_all(client, database_id)
    existing = set(
        spec.model.objects.exclude(notion_page_id=None).values_list("notion_page_id", flat=True)
    )
    result = Result()
    with transaction.atomic():
        for page in pages:
            result.leidas += 1
            key = page_key(page)
            if page.get("archived") or page.get("in_trash") or not key:
                result.omitidas += 1
                continue
            if key in existing:
                result.existian += 1
                continue
            props = Props(page)
            data = spec.build(props)
            if data is None:
                result.omitidas += 1
                continue
            ref = _referencia(data)
            _ajustar_largos(spec.model, data, ref, result.avisos)
            # Se valida igual que lo haría el modelo, también en --dry-run: una fila que la base
            # rechazaría se omite con aviso en vez de cortar la importación de toda la base.
            errores = _errores(spec.model, key, data)
            if errores:
                result.omitidas += 1
                result.avisos.append(f"«{ref}» no se importa: {errores}")
                continue
            result.creadas += 1
            existing.add(key)
            if dry_run:
                continue
            if spec.with_content:
                data["markdown"] = page_markdown(client, page["id"])
            obj = spec.model.objects.create(notion_page_id=key, **data)
            created = props.created()
            if spec.created_field and created:
                spec.model.objects.filter(pk=obj.pk).update(**{spec.created_field: created})
    return result
