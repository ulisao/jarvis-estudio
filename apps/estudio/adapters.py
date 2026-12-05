"""Adaptadores de los puertos personales sobre la base de datos (11.E2).

Dotted paths para `JARVIS_PORTS` (los pone `PERSONAL_BACKEND=db`):
`apps.estudio.adapters.DbPersonalContext` (`personal_context` y `personal_writer`) y
`apps.estudio.adapters.DbWorkPlanWriter` (`work_plan_writer`).

URLs del panel que devuelven (las implementa 11.P*; `PANEL_BASE_URL` + path):
- `/panel/agenda/`: tareas y compromisos (`Item.url`).
- `/panel/ideas/`: ideas (`Item.url`).
- `/panel/consultas/planes/<id>/`: un `PlanTrabajo` (lo que devuelve `publish`).
"""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import Any, Callable
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone

from apps.consultas.models import Consulta
from apps.personal import notion
from apps.personal.context import NotionPersonalContext, _warning
from apps.personal.notion import PersonalReadError
from apps.personal.notion_write import ALIASES, _norm, date_start
from core.contracts import Item

from .models import Compromiso, Idea, PlanTrabajo, Tarea

log = logging.getLogger(__name__)

AGENDA_PATH = "/panel/agenda/"
IDEAS_PATH = "/panel/ideas/"
PLAN_PATH = "/panel/consultas/planes/{id}/"

# Bases de Notion que ya viven en la base de datos: lo que Notion devuelva de ellas se ignora.
MIGRATED_BASES = frozenset(
    _norm(n)
    for n in (
        "Trabajo",
        "Compromisos y agenda",
        "Ideas",
        "Proyectos personales",
        "Contactos",
        "Finanzas",
        "Planes",
        "Contenido",
    )
)


def panel_url(path: str) -> str:
    return settings.PANEL_BASE_URL.rstrip("/") + path


def _tarea_item(t: Tarea, tz: ZoneInfo) -> Item:
    return Item(
        titulo=t.titulo,
        base="Trabajo",
        fecha=datetime.combine(t.fecha, t.hora or time(0), tz) if t.fecha else None,
        todo_el_dia=t.hora is None,
        estado=t.get_estado_display(),
        notas=t.notas,
        url=panel_url(AGENDA_PATH),
        id=str(t.pk),
    )


def _compromiso_item(c: Compromiso, tz: ZoneInfo) -> Item:
    return Item(
        titulo=c.titulo,
        base="Compromisos y agenda",
        fecha=c.inicio.astimezone(tz),
        todo_el_dia=c.todo_el_dia,
        notas=c.notas,
        url=panel_url(AGENDA_PATH),
        id=str(c.pk),
    )


class DbPersonalContext:
    """`PersonalContext` + `PersonalWriter` sobre `apps.estudio`.

    - `today_items()`: Tareas no hechas con fecha de hoy (Córdoba) y Compromisos de hoy, más lo
      que devuelva `NotionPersonalContext` (Google Calendar y las fuentes de Notion que no se
      migraron, como Académico) sin las bases migradas. Mismo orden que el contexto de Notion.
    - `week_deadlines()`: lo mismo de mañana a hoy+7.
    - Si Notion (o el calendario) falla, sigue con la base y agrega al principio el `Item` de
      aviso "⚠️ No pude leer Notion".
    - `add_item(base, ...)`: `Ideas` → `Idea`, `Compromisos y agenda` (y alias) → `Compromiso`,
      `Trabajo` → `Tarea`; cualquier otra base se delega en Notion (`NotionWriter`).
    """

    def __init__(
        self,
        notion: Any | None = None,
        now: Callable[[], datetime] | datetime | None = None,
        tz: ZoneInfo = notion.CORDOBA,
    ) -> None:
        self._notion = notion
        self._now = now
        self.tz = tz

    @property
    def notion(self) -> Any:
        if self._notion is None:
            self._notion = NotionPersonalContext(now=self._now, tz=self.tz)
        return self._notion

    def now(self) -> datetime:
        if callable(self._now):
            return self._now()
        if isinstance(self._now, datetime):
            return self._now
        return timezone.now()

    def today(self) -> date:
        return self.now().astimezone(self.tz).date()

    def clear_cache(self) -> None:
        clear = getattr(self.notion, "clear_cache", None)
        if clear:
            clear()

    # --- lectura ------------------------------------------------------------------

    def _from_notion(self, read: Callable[[], list[Item]]) -> list[Item]:
        try:
            items = read()
        except PersonalReadError as exc:
            log.warning("Notion no disponible; sigo solo con la base: %s", exc)
            return [_warning("No pude leer Notion")]
        return [i for i in items if i.base == "Aviso" or _norm(i.base) not in MIGRATED_BASES]

    def _db_items(self, first: date, last: date) -> list[Item]:
        """Tareas no hechas y compromisos con fecha entre `first` y `last` (días locales)."""
        start = datetime.combine(first, time(0), self.tz)
        end = datetime.combine(last + timedelta(days=1), time(0), self.tz)
        tareas = Tarea.objects.filter(fecha__gte=first, fecha__lte=last).exclude(estado=Tarea.Estado.HECHA)
        compromisos = Compromiso.objects.filter(inicio__gte=start, inicio__lt=end)
        return [_tarea_item(t, self.tz) for t in tareas] + [_compromiso_item(c, self.tz) for c in compromisos]

    @staticmethod
    def _merge(warnings: list[Item], items: list[Item]) -> list[Item]:
        # Un evento con el mismo título y la misma fecha se cuenta una vez (gana el de la base).
        seen: set[tuple[str, datetime | None]] = set()
        rows: list[Item] = []
        for i in items:
            key = (i.titulo.casefold(), i.fecha)
            if key not in seen:
                seen.add(key)
                rows.append(i)
        rows.sort(key=lambda i: (not i.todo_el_dia, i.fecha, i.titulo.casefold()))
        return warnings + rows

    def _read(self, first: date, last: date, notion_read: Callable[[], list[Item]]) -> list[Item]:
        notion_items = self._from_notion(notion_read)
        warnings = [i for i in notion_items if i.base == "Aviso"]
        others = [i for i in notion_items if i.base != "Aviso"]
        return self._merge(warnings, self._db_items(first, last) + others)

    def today_items(self) -> list[Item]:
        today = self.today()
        return self._read(today, today, lambda: self.notion.today_items())

    def week_deadlines(self) -> list[Item]:
        today = self.today()
        return self._read(
            today + timedelta(days=1),
            today + timedelta(days=notion.HORIZON_DAYS),
            lambda: self.notion.week_deadlines(),
        )

    # --- escritura ----------------------------------------------------------------

    def add_item(
        self, base: str, titulo: str, fecha: datetime | None = None, notas: str | None = None
    ) -> Item:
        key = _norm(base)
        key = _norm(ALIASES.get(key, key))
        titulo = (titulo or "").strip()
        notas = (notas or "").strip()
        if key == "ideas":
            return self._add_idea(titulo, notas)
        if key == "compromisos y agenda":
            return self._add_compromiso(titulo, fecha, notas)
        if key == "trabajo":
            return self._add_tarea(titulo, fecha, notas)
        return self.notion.add_item(base, titulo, fecha=fecha, notas=notas or None)

    @staticmethod
    def _require_title(titulo: str) -> None:
        if not titulo:
            raise ValueError("El título no puede estar vacío.")

    def _add_idea(self, titulo: str, notas: str) -> Item:
        self._require_title(titulo)
        idea = Idea.objects.create(titulo=titulo, notas=notas)
        return Item(
            titulo=titulo, base="Ideas", notas=notas, url=panel_url(IDEAS_PATH), id=str(idea.pk),
            fecha=None,
        )

    def _add_compromiso(self, titulo: str, fecha: datetime | None, notas: str) -> Item:
        self._require_title(titulo)
        if fecha is None:  # sin fecha: queda hoy, todo el día
            fecha = datetime.combine(self.today(), time(0), self.tz)
        _, item_fecha, todo_el_dia = date_start(fecha, self.tz)
        c = Compromiso.objects.create(titulo=titulo, inicio=item_fecha, todo_el_dia=todo_el_dia, notas=notas)
        return _compromiso_item(c, self.tz)

    def _add_tarea(self, titulo: str, fecha: datetime | None, notas: str) -> Item:
        self._require_title(titulo)
        dia, hora = None, None
        if fecha is not None:
            _, item_fecha, todo_el_dia = date_start(fecha, self.tz)
            dia = item_fecha.date()
            hora = None if todo_el_dia else item_fecha.astimezone(self.tz).time()
        t = Tarea.objects.create(titulo=titulo, fecha=dia, hora=hora, notas=notas)
        return _tarea_item(t, self.tz)


class DbWorkPlanWriter:
    """`WorkPlanWriter`: guarda el plan como `PlanTrabajo` y devuelve su URL en el panel.

    `propiedades["Estado"]` (nuevo/revisado/enviado/descartado/incompleto; otro valor = nuevo)
    fija el estado, y `Nombre` + `Negocio` ligan la `Consulta` más reciente que coincida.
    """

    def publish(self, titulo: str, markdown: str, *, propiedades: dict[str, Any] | None = None) -> str:
        titulo = (titulo or "").strip()
        if not titulo:
            raise ValueError("El título del plan no puede estar vacío.")
        props = {str(k): str(v) for k, v in (propiedades or {}).items() if v is not None}
        estado = props.get("Estado", "").strip().lower()
        if estado not in PlanTrabajo.Estado.values:
            estado = PlanTrabajo.Estado.NUEVO
        plan = PlanTrabajo.objects.create(
            titulo=titulo,
            markdown=markdown or "",
            propiedades=props,
            estado=estado,
            consulta=self._consulta(props),
        )
        log.info("Plan de trabajo %s guardado en la base", plan.pk)
        return panel_url(PLAN_PATH.format(id=plan.pk))

    @staticmethod
    def _consulta(props: dict[str, str]) -> Consulta | None:
        nombre = props.get("Nombre", "").strip()
        if not nombre:
            return None
        return Consulta.objects.filter(nombre=nombre, negocio=props.get("Negocio", "").strip()).first()
