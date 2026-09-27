"""Interfaces (puertos) entre agentes, como `typing.Protocol`.

Cada agente programa contra estos Protocols y obtiene la implementación activa
con `core.contracts.registry`. Python puro: no importa Django.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal, Protocol, runtime_checkable

from .types import (
    ButtonRows,
    Call,
    Deliverable,
    GeneratedContent,
    Interaction,
    InteractionKind,
    Item,
    Lead,
    LeadScore,
    LeadSource,
    LeadStatus,
    PlaceData,
    SentMessage,
    ServiceKind,
)

ModelAlias = Literal["haiku", "sonnet"]


# --- Excepciones de contrato ----------------------------------------------------


class ContractError(Exception):
    """Base de las excepciones de contrato."""


class LeadNotFound(ContractError, KeyError):
    """El `lead_id` no existe."""


class BudgetExceeded(ContractError):
    """`core.costs` no permite el gasto (ni siquiera con el modelo más barato)."""


class BatchNotReady(ContractError):
    """El batch todavía se está procesando; reintentar más tarde."""


# --- Datos (apps/leads) ---------------------------------------------------------


@runtime_checkable
class LeadRepository(Protocol):
    """CRM de leads. Implementa: Agente Datos (1.D1)."""

    def upsert_from_place(self, place: PlaceData) -> Lead:
        """Crea o actualiza por `place_id`. Actualiza datos de Places y `refreshed_at`;
        nunca pisa `status`, `score`, `motivo` ni `servicio_sugerido`."""
        ...

    def create_manual(
        self,
        nombre: str,
        telefono: str = "",
        *,
        rubro: str = "",
        localidad: str = "",
        status: LeadStatus = LeadStatus.CONTACTAR,
        source: LeadSource = LeadSource.MANUAL,
    ) -> Lead:
        """Lead sin `place_id` (llamada de voz 2.V3, carga manual)."""
        ...

    def get(self, lead_id: int) -> Lead | None:
        """El lead o `None` si no existe."""
        ...

    def pending_for_brief(self, n: int, now: datetime | None = None) -> list[Lead]:
        """Hasta `n` leads para el brief: `sugerido`, más `mas_tarde` con
        `next_action_at <= now`. Orden: score desc (sin score al final), luego id."""
        ...

    def set_status(
        self, lead_id: int, status: LeadStatus, next_action_at: datetime | None = None
    ) -> Lead:
        """Cambia el estado y fija `next_action_at` (None lo borra).
        Lanza `LeadNotFound`."""
        ...

    def save_score(self, lead_id: int, score: LeadScore) -> Lead:
        """Guarda score, motivo y servicio sugerido. No cambia el estado."""
        ...

    def list_by_status(self, status: LeadStatus) -> list[Lead]:
        """Leads en ese estado. Orden: `next_action_at` asc (None al final), luego
        score desc."""
        ...

    def search(self, text: str) -> list[Lead]:
        """Búsqueda por nombre, sin distinguir mayúsculas. Orden: score desc."""
        ...

    def find_by_phone(self, phone: str) -> Lead | None:
        """Primer lead cuyo teléfono coincide según `normalize_phone`."""
        ...

    def stale(self, days: int, now: datetime | None = None) -> list[Lead]:
        """Leads con `place_id` cuyo `refreshed_at` tiene más de `days` días."""
        ...

    def add_interaction(
        self, lead_id: int, kind: InteractionKind, text: str, **extra: Any
    ) -> Interaction:
        """Agrega una entrada al historial. `extra` debe ser serializable a JSON.
        Lanza `LeadNotFound`."""
        ...

    def interactions(self, lead_id: int) -> list[Interaction]:
        """Historial del lead, del más viejo al más nuevo."""
        ...


# --- IA (apps/llm) --------------------------------------------------------------


@runtime_checkable
class LLMClient(Protocol):
    """Acceso a Claude con control de costos. Implementa: Agente IA (1.I1–1.I2, 3.I1).

    Toda llamada pasa por `core.costs`. Si no hay presupuesto ni para Haiku,
    lanza `BudgetExceeded`.
    """

    def score_leads_batch(self, leads: list[Lead]) -> str:
        """Manda un batch de puntuación (Batch API) y devuelve el `batch_id`."""
        ...

    def collect_batch(self, batch_id: str) -> list[LeadScore]:
        """Resultados válidos del batch (los inválidos se descartan y se loguean).
        Lanza `BatchNotReady` si todavía no terminó."""
        ...

    def complete(
        self,
        prompt: str,
        model: ModelAlias = "haiku",
        max_tokens: int = 1024,
        system: str | None = None,
    ) -> str:
        """Una respuesta de texto. `system` fijo se cachea (prompt caching).
        Con `sonnet` sin presupuesto cae a `haiku`."""
        ...

    def generate_content(
        self,
        kind: ServiceKind,
        lead_context: dict[str, Any],
        schema: dict[str, Any],
        *,
        previous_error: str | None = None,
    ) -> GeneratedContent:
        """`content.json` para una plantilla de la Fábrica, generado según `schema`
        (lo valida el llamador). Lo que no se puede inferir queda como `"[COMPLETAR]"`.
        `previous_error`: errores de validación del intento anterior, para un reintento."""
        ...


# --- Telegram (apps/bot) --------------------------------------------------------


@runtime_checkable
class Notifier(Protocol):
    """Mensajes a Ulises por Telegram (solo al owner). Implementa: Agente Telegram (1.T1)."""

    def send(self, text: str, buttons: ButtonRows | None = None) -> SentMessage:
        """Mensaje normal. `buttons` son filas de `Button` (teclado inline)."""
        ...

    def send_urgent(self, text: str, call_link: str | None = None) -> SentMessage:
        """Mensaje con notificación sonora. `call_link` (`tel:+54...`) agrega botones
        para llamar / WhatsApp."""
        ...


# --- Personal (apps/personal) ---------------------------------------------------


@runtime_checkable
class CalendarPort(Protocol):
    """Agenda de Ulises. Implementa: Agente Personal (4.P2); fake hasta entonces
    (libre lun–vie 18–21 h, hora de Córdoba)."""

    def is_available(self, dt: datetime) -> bool:
        """True si `dt` cae en la franja configurada y no hay evento."""
        ...

    def create_event(self, title: str, start: datetime, minutes: int = 30) -> str:
        """Crea el evento y devuelve su id."""
        ...


@runtime_checkable
class PersonalContext(Protocol):
    """Lectura del contexto personal (Notion + calendario). Implementa: Agente Personal (4.P1)."""

    def today_items(self) -> list[Item]:
        """Items de hoy (hora local), ordenados por fecha."""
        ...

    def week_deadlines(self) -> list[Item]:
        """Vencimientos de mañana a hoy+7 (lo de hoy va en `today_items`), ordenados por fecha."""
        ...


@runtime_checkable
class PersonalWriter(Protocol):
    """Escritura en Notion, solo creación. Implementa: Agente Personal (4.P3)."""

    def add_item(
        self, base: str, titulo: str, fecha: datetime | None = None, notas: str | None = None
    ) -> Item:
        """Crea una página en `base` (Ideas, Compromisos, Académico). Nunca edita ni borra."""
        ...


# --- Voz (apps/voice) -----------------------------------------------------------


@runtime_checkable
class CallLog(Protocol):
    """Registro de llamadas de voz. Implementa: Agente Voz (2.V3)."""

    def record(self, call: Call) -> Call:
        """Guarda la llamada (idempotente por `vapi_call_id`) y la devuelve con `id`."""
        ...

    def recent(self, n: int = 10) -> list[Call]:
        """Últimas `n` llamadas, la más nueva primero."""
        ...

    def pending_callbacks(self) -> list[Call]:
        """Llamadas con `callback_pendiente=True`, la más vieja primero."""
        ...


# --- Fábrica (apps/factory) -----------------------------------------------------


@runtime_checkable
class ServiceBuilder(Protocol):
    """Arma borradores con preview. Implementa: Agente Fábrica (3.F4)."""

    def estimate_usd(self, kind: ServiceKind) -> Decimal:
        """Costo estimado de un build (para confirmar en `/armar`)."""
        ...

    def build(self, kind: ServiceKind, lead_id: int) -> Deliverable:
        """Genera contenido, compila la plantilla y sube el preview.
        Lanza `LeadNotFound` o `BudgetExceeded`."""
        ...

    def get(self, deliverable_id: int) -> Deliverable | None:
        """Un borrador ya armado, o None si no existe."""
        ...
