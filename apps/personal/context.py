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

from . import calendar as gcal
from . import notion
from .notion import PersonalReadError
from .notion_write import CreateOnlyNotionClient, NotionWriter

log = logging.getLogger(__name__)

CALENDAR_ORDEN = 10**6  # a igual hora, los eventos van después de las páginas de Notion


def _warning(text: str) -> Item:
    """Item sintético de aviso: sin fecha, así el brief lo muestra como "• ⚠️ ... (Aviso)"."""
    return Item(titulo=f"⚠️ {text}", base="Aviso", estado="error")


class NotionPersonalContext:
    """Items de hoy y vencimientos de la semana leídos de las `NotionSource` activas.

    - `today_items()`: no terminados cuya fecha (o rango) incluye hoy (Córdoba). Orden:
      los de todo el día primero (su `fecha` es 00:00), después por hora; desempata
      `NotionSource.orden` y el título. Un rango que empezó antes queda con su inicio.
    - `week_deadlines()`: no terminados cuyo vencimiento (fin del rango, o la fecha)
      cae entre mañana y hoy+7, ordenados por fecha. Para rangos `fecha` es el fin.
      Suma los eventos de Google Calendar de hoy (4.P5, `calendar.events_for_day`, caché de
      10 min). Sin credencial de Google = no configurado → solo Notion. Si UNA fuente
      falla (4.P6: "falló" ≠ "vacío"), devuelve la otra más un `Item` de aviso al principio
      ("⚠️ No pude leer el calendario" / "⚠️ No pude leer Notion", base "Aviso"); si fallan las
      dos, levanta `PersonalReadError` (el brief muestra su sección como no leída).
    - `week_deadlines()` sigue siendo solo Notion (el doc de 4.T1 pide calendario solo en "hoy").
    - Sin `NOTION_TOKEN` o sin fuentes activas → [] y un log (no configurado, no es un fallo).
    Un error leyendo Notion levanta `PersonalReadError` (también en `week_deadlines`).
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
        gcal.clear_events_cache()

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

    def _calendar_items(self, today: date) -> list[Item]:
        """Eventos de Google Calendar de hoy. Sin credencial = no configurado → [] y un warning;
        cualquier otro fallo levanta `PersonalReadError`."""
        try:
            return gcal.events_for_day(today)
        except gcal.NotAuthorized as exc:
            log.warning("Google Calendar sin autorizar; 'hoy' sin eventos: %s", exc)
            return []
        except gcal.CalendarError as exc:
            log.warning("Google Calendar no disponible: %s", exc)
            raise PersonalReadError(f"no pude leer Google Calendar: {exc}") from exc
        except Exception as exc:
            log.exception("error inesperado leyendo Google Calendar")
            raise PersonalReadError("no pude leer Google Calendar") from exc

    def today_items(self) -> list[Item]:
        today = self.today()
        # Degradación parcial (4.P6): si una fuente falla se devuelve la otra más un aviso
        # (primero en la lista); si fallan las dos, se levanta.
        warnings: list[Item] = []
        errors: list[PersonalReadError] = []
        try:
            entries = self._entries(today)
        except PersonalReadError as exc:
            errors.append(exc)
            entries = []
            warnings.append(_warning("No pude leer Notion"))
        try:
            calendar_items = self._calendar_items(today)
        except PersonalReadError as exc:
            errors.append(exc)
            calendar_items = []
            warnings.append(_warning("No pude leer el calendario"))
        if len(errors) == 2:
            raise PersonalReadError("; ".join(str(e) for e in errors)) from errors[0]
        rows = [(o, e.item) for o, e in entries if e.start_day <= today <= e.end_day]
        # Un evento con el mismo título y la misma fecha que una página de Notion se cuenta una vez.
        seen = {(i.titulo.casefold(), i.fecha) for _, i in rows}
        rows.extend(
            (CALENDAR_ORDEN, i) for i in calendar_items if (i.titulo.casefold(), i.fecha) not in seen
        )
        rows.sort(key=lambda r: (not r[1].todo_el_dia, r[1].fecha, r[0], r[1].titulo.casefold()))
        return warnings + [copy.deepcopy(i) for _, i in rows]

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
