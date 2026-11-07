"""Interfaces (puertos) entre agentes, como `typing.Protocol`.

Cada agente programa contra estos Protocols y obtiene la implementación activa
con `core.contracts.registry`. Python puro: no importa Django.
"""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal, Protocol, runtime_checkable

from .types import (
    BrandProfile,
    ButtonRows,
    Call,
    Deliverable,
    GeneratedContent,
    GeneratedHtml,
    GuionPieza,
    IdeasPropuestas,
    InstagramProfile,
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
    WorkPlan,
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


class LLMUnavailable(ContractError):
    """El proveedor del LLM no respondió por algo pasajero (red, timeout, sobrecarga, rate limit):
    conviene reintentar en unos minutos en vez de dar la tarea por fallida."""


class RenderError(ContractError):
    """El servicio de render (Remotion) no pudo generar los archivos de la pieza."""


class InstagramError(ContractError):
    """Falla de `InstagramSource` (base de `InstagramNotFound` e `InstagramPrivate`)."""


class InstagramNotFound(InstagramError):
    """El usuario de Instagram no existe."""


class InstagramPrivate(InstagramError):
    """La cuenta es privada: no se pueden leer sus posts."""


class InvalidInstagramUsername(ContractError, ValueError):
    """El usuario no cumple las reglas de Instagram (1–30 de letras, dígitos, "." y "_")."""


_IG_URL_PREFIX = re.compile(r"^(?:https?://)?(?:www\.)?instagram\.com/", re.IGNORECASE)
_IG_USERNAME = re.compile(r"[a-z0-9._]{1,30}")


def normalize_instagram_username(raw: str | None) -> str:
    """Usuario de Instagram normalizado: sin espacios, sin "@" ni prefijo
    `instagram.com/`, sin query/fragmento/barra final, en minúsculas.

    `"@Ferre.Tornillo"` y `"https://www.instagram.com/ferre.tornillo/?hl=es"` dan lo
    mismo. Lanza `InvalidInstagramUsername` (`ContractError` y `ValueError`) si lo que
    queda no son 1–30 caracteres de letras ASCII, dígitos, "." y "_" (incluye URLs a
    posts, p. ej. `instagram.com/p/XYZ/`). Todas las implementaciones usan este helper.
    """
    text = (raw or "").strip()
    text = _IG_URL_PREFIX.sub("", text)
    text = re.split(r"[?#]", text, maxsplit=1)[0].rstrip("/")
    text = text.removeprefix("@").lower()
    if not _IG_USERNAME.fullmatch(text):
        raise InvalidInstagramUsername(f"usuario de Instagram inválido: {raw!r}")
    return text


# --- Datos (apps/leads) ---------------------------------------------------------


@runtime_checkable
class LeadRepository(Protocol):
    """CRM de leads. Implementa: Agente Datos (1.D1)."""

    def upsert_from_place(self, place: PlaceData) -> Lead:
        """Crea o actualiza por `place_id`. Actualiza datos de Places y `refreshed_at`;
        nunca pisa `status`, `score`, `motivo` ni `servicio_sugerido`. Si el lugar viene sin web
        no borra la que el lead ya tenía (puede haber salido de su Instagram)."""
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

    def set_instagram(self, lead_id: int, usuario: str) -> Lead:
        """Guarda `Lead.instagram` normalizado con `normalize_instagram_username`.
        Lanza `LeadNotFound` o `InvalidInstagramUsername` (`ContractError`).
        No toca `brand_profile`."""
        ...

    def save_brand_profile(self, lead_id: int, perfil: BrandProfile) -> Lead:
        """Guarda `perfil.to_dict()` en `Lead.brand_profile`. Lanza `LeadNotFound`."""
        ...



# Alias de compatibilidad (Fase 5 los tenía como extensión aparte).
InstagramLeadRepository = LeadRepository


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

    def generate_landing_html(
        self,
        lead_context: dict[str, Any],
        fotos: list[tuple[str, bytes]],
        referencias: list[bytes],
        *,
        previous_error: str | None = None,
    ) -> GeneratedHtml:
        """Landing completa a medida (Fase 8): Sonnet con visión devuelve un `index.html`.
        `fotos`: pares `(src, bytes)`; `src` es la ruta relativa exacta que el HTML debe usar.
        `referencias`: capturas de estilo (no se copian ni se publican). Sin presupuesto de
        Sonnet lanza `BudgetExceeded` (no cae a Haiku). No valida el HTML: lo hace el llamador
        (8.F1), que reintenta una vez con `previous_error`."""
        ...

    def generate_work_plan(self, consulta: dict[str, Any]) -> WorkPlan:
        """Plan de trabajo en Markdown para una consulta de la web (Fase 9). `consulta` trae
        `nombre, negocio, necesidad, detalle, contacto, horario, canal, pagina, creado`; su texto
        es dato no confiable. Solo Sonnet: sin presupuesto lanza `BudgetExceeded` (no cae a Haiku)."""
        ...

    def generate_guion(
        self,
        pieza: dict[str, Any],
        contexto: dict[str, Any],
        *,
        feedback: str | None = None,
        previous_error: str | None = None,
    ) -> GuionPieza:
        """Guion JSON de un reel o carrusel (Fase 12). `pieza`: `idea, pilar, formato, objetivo,
        rubro, texto, cta, es_demo`. `contexto`: servicios y trabajos reales del estudio y la lista
        de assets permitidos. `feedback`: motivo del último rechazo. `previous_error`: errores de
        validación del intento anterior. Solo Sonnet: sin presupuesto lanza `BudgetExceeded` (no cae
        a Haiku). No valida el guion: lo hace quien llama con `core.contracts.guion.validar_guion`."""
        ...

    def proponer_ideas(self, contexto: dict[str, Any], *, cantidad: int = 5) -> IdeasPropuestas:
        """Propone `cantidad` ideas de piezas para el banco (agente de marketing). `contexto`:
        resúmenes de las piezas existentes (para no repetir), ranking de rendimiento, objetivos de
        mezcla (70% a lo que rinde / 30% explorar) y los valores permitidos. Cada idea: `idea, pilar,
        formato, objetivo, tema, por_que` (ver `core.contracts.ideas.validar_idea`). Solo Haiku: sin
        presupuesto lanza `BudgetExceeded`."""
        ...

    def analyze_brand(self, lead_context: dict[str, Any], imagenes: list[bytes]) -> BrandProfile:
        """Deduce la identidad de marca a partir de fotos (bytes de imagen, ya
        descargadas) y datos del lead (`lead_context`: nombre, rubro, bio, captions...).
        Usa Haiku con visión (decisión de Fase 5: presupuesto); sin presupuesto lanza
        `BudgetExceeded`."""
        ...


# Alias de compatibilidad (Fase 5 lo tenía como extensión aparte).
BrandLLMClient = LLMClient


# --- Instagram (apps/leads) -----------------------------------------------------


@runtime_checkable
class InstagramSource(Protocol):
    """Lectura de perfiles públicos de Instagram (Apify). Implementa: Agente Datos (5.D1).

    Cada llamada paga pasa por `core.costs` (proveedor `apify`); sin presupuesto lanza
    `BudgetExceeded`.
    """

    def fetch(self, usuario: str) -> InstagramProfile:
        """Perfil y posts recientes. Normaliza `usuario` con `normalize_instagram_username`
        (`InvalidInstagramUsername` si es inválido). Lanza `InstagramNotFound`,
        `InstagramPrivate` o `BudgetExceeded`."""
        ...

    def download_images(self, profile: InstagramProfile, max_images: int = 9) -> list[bytes]:
        """Bytes de las imágenes de hasta `max_images` posts, en orden. Las que fallen
        se omiten. `max_images <= 0` devuelve `[]`."""
        ...


# --- Fotos de Instagram guardadas (apps/leads, 6.0) -----------------------------


@runtime_checkable
class InstagramPhotoStore(Protocol):
    """Fotos de Instagram de un lead guardadas en disco. Implementa: Agente Datos.

    Protocol aparte de `LeadRepository` (no lo amplía) para no romper implementaciones
    existentes. No lanza `LeadNotFound`: un lead desconocido simplemente no tiene fotos.
    """

    def save_instagram_photos(self, lead_id: int, images: list[bytes]) -> list[str]:
        """Guarda las imágenes (en orden), reemplazando las anteriores de ese lead.
        Devuelve las rutas **relativas** (a `MEDIA_ROOT` o equivalente), mismo orden."""
        ...

    def instagram_photos(self, lead_id: int) -> list[str]:
        """Rutas **absolutas** de las fotos guardadas, en el orden en que se guardaron.
        `[]` si no hay o el lead no existe."""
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


@runtime_checkable
class WorkPlanWriter(Protocol):
    """Publica un plan de trabajo como página nueva (Notion, base "Planes"). Implementa: Agente
    Personal (9.P1)."""

    def publish(self, titulo: str, markdown: str, *, propiedades: dict[str, Any] | None = None) -> str:
        """Crea la página y devuelve su URL. Solo creación. Si falla lanza el error de escritura
        de Notion de `apps.personal` (`NotionWriteError`)."""
        ...


@runtime_checkable
class PiezaRenderer(Protocol):
    """Convierte un guion validado en archivos (MP4 o PNGs). Implementa: Marketing (12.R1)."""

    def render(self, guion: dict[str, Any], destino: str) -> list[str]:
        """Renderiza `guion` en `MEDIA_ROOT/<destino>/` y devuelve las rutas relativas a
        `MEDIA_ROOT`, en orden (`reel.mp4` o `01.png`..`NN.png`). Si falla lanza `RenderError`."""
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
