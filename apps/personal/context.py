"""`PersonalContext` y `PersonalWriter` reales sobre Notion (4.P1, 4.P3).

Dotted path para `JARVIS_PORTS["personal_context"]` y `JARVIS_PORTS["personal_writer"]`:
`apps.personal.context.NotionPersonalContext` (dos instancias comparten la caché de Django,
y `add_item` la vacía, así lo creado aparece en el próximo `today_items`).
"""

from __future__ import annotations

import copy
import logging
from datetime import date, datetime, timedelta
from typing import Any, Callable
from zoneinfo import ZoneInfo

from core.contracts import Item

from . import notion
from .notion_write import CreateOnlyNotionClient, NotionWriter

log = logging.getLogger(__name__)


class NotionPersonalContext:
    """Items de hoy y vencimientos de la semana leídos de las `NotionSource` activas.

    - `today_items()`: no terminados cuya fecha (o rango) incluye hoy (Córdoba). Orden:
      los de todo el día primero (su `fecha` es 00:00), después por hora; desempata
      `NotionSource.orden` y el título. Un rango que empezó antes queda con su inicio.
    - `week_deadlines()`: no terminados cuyo vencimiento (fin del rango, o la fecha)
      cae entre mañana y hoy+7, ordenados por fecha. Para rangos `fecha` es el fin.
    - Sin `NOTION_TOKEN` o sin fuentes activas → [] y un log; nunca levanta.
    - `add_item(...)`: ver `notion_write.NotionWriter` (solo crea; levanta `ValueError`,
      `NotionNotConfigured` o `NotionWriteError`).
    """

    def __init__(
        self,
        client: Any | None = None,
        now: Callable[[], datetime] | datetime | None = None,
        tz: ZoneInfo = notion.CORDOBA,
        writer_client: CreateOnlyNotionClient | None = None,
    ) -> None:
        self._client = client
        self._now = now
        self.tz = tz
        self._writer = NotionWriter(client=writer_client, tz=tz)

    def now(self) -> datetime:
        if callable(self._now):
            return self._now()
        if isinstance(self._now, datetime):
            return self._now
        from django.utils import timezone

        return timezone.now()

    def today(self) -> date:
        return self.now().astimezone(self.tz).date()

    def clear_cache(self) -> None:
        notion.clear_cache()

    def _entries(self, today: date) -> list[tuple[int, notion.Entry]]:
        sources = notion.active_sources()
        if not sources:
            log.info("Notion: no hay fuentes activas con database_id; contexto personal vacío")
            return []
        client = self._client or notion.make_client()
        if client is None:
            log.warning("Notion: falta NOTION_TOKEN; contexto personal vacío")
            return []
        self._client = client
        out: list[tuple[int, notion.Entry]] = []
        for source in sources:
            out.extend((source.orden, e) for e in notion.source_entries(client, source, today, self.tz))
        return out

    def today_items(self) -> list[Item]:
        today = self.today()
        rows = [(o, e) for o, e in self._entries(today) if e.start_day <= today <= e.end_day]
        rows.sort(key=lambda r: (not r[1].item.todo_el_dia, r[1].item.fecha, r[0], r[1].item.titulo.casefold()))
        return [copy.deepcopy(e.item) for _, e in rows]

    def week_deadlines(self) -> list[Item]:
        today = self.today()
        first, last = today + timedelta(days=1), today + timedelta(days=notion.HORIZON_DAYS)
        items: list[tuple[int, Item]] = []
        for orden, e in self._entries(today):
            if not first <= e.end_day <= last:
                continue
            item = copy.deepcopy(e.item)
            if e.end_day != e.start_day or e.end != item.fecha:
                item.fecha, item.todo_el_dia = e.end, e.end_all_day
            items.append((orden, item))
        items.sort(key=lambda r: (r[1].fecha, r[0], r[1].titulo.casefold()))
        return [i for _, i in items]

    def add_item(
        self, base: str, titulo: str, fecha: datetime | None = None, notas: str | None = None
    ) -> Item:
        return self._writer.add_item(base, titulo, fecha=fecha, notas=notas)
