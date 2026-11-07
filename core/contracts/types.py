"""Tipos de datos compartidos entre agentes (dataclasses + enums).

Python puro: este módulo no importa Django. Reglas:
- Todo `datetime` es *aware* (con zona). Los fakes rechazan datetimes naive.
- Todo monto de dinero es `Decimal`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import quote
from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from typing import Any


# --- Enums ----------------------------------------------------------------------


class LeadStatus(StrEnum):
    """Estado de un lead en el CRM."""

    NUEVO = "nuevo"  # recién traído de Places, sin puntuar
    SUGERIDO = "sugerido"  # puntuado, candidato para el brief
    CONTACTAR = "contactar"  # Ulises decidió contactarlo
    CONTACTADO = "contactado"
    REUNION = "reunion"
    CLIENTE = "cliente"
    DESCARTADO = "descartado"
    MAS_TARDE = "mas_tarde"  # vuelve al brief cuando vence `next_action_at`


class ServiceKind(StrEnum):
    """Servicio que ofrece el estudio (sugerido por la IA o armado por la Fábrica)."""

    LANDING = "landing"
    BOT_WHATSAPP = "bot_whatsapp"
    RECEPCIONISTA = "recepcionista"
    NINGUNO = "ninguno"


class InteractionKind(StrEnum):
    """Tipo de `Interaction` (historial de un lead)."""

    NOTA = "nota"  # nota manual (/nota, audio con intención nota_lead)
    LLAMADA = "llamada"  # llamada de voz terminada (Vapi)
    CALLBACK = "callback"  # pidió que lo llamen (schedule_callback)
    CONTACTO = "contacto"  # Ulises lo contactó por fuera (WhatsApp, visita, etc.)
    ESTADO = "estado"  # cambio de estado registrado por el sistema


class DeliverableStatus(StrEnum):
    BORRADOR = "borrador"
    ENVIADO = "enviado"
    APROBADO = "aprobado"
    DESCARTADO = "descartado"


class LeadSource(StrEnum):
    PLACES = "places"
    MANUAL = "manual"
    VOZ = "voz"


# --- Helpers --------------------------------------------------------------------


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_aware(dt: datetime | None, name: str = "datetime") -> datetime | None:
    """Devuelve `dt` tal cual; lanza ValueError si es naive."""
    if dt is not None and (dt.tzinfo is None or dt.tzinfo.utcoffset(dt) is None):
        raise ValueError(f"{name} tiene que ser aware (con zona horaria): {dt!r}")
    return dt


def normalize_phone(phone: str | None) -> str:
    """Normaliza un teléfono argentino para comparar (best effort).

    Deja solo dígitos, saca el prefijo país `54`, el `9` de celulares y el `0` de
    larga distancia, y se queda con los últimos 10 dígitos (área + número).
    `"+54 9 3472 12-3456"` y `"03472 123456"` dan lo mismo: `"3472123456"`.
    """
    digits = re.sub(r"\D", "", phone or "")
    if digits.startswith("54"):
        digits = digits[2:]
    if digits.startswith("9") and len(digits) == 11:
        digits = digits[1:]
    digits = digits.lstrip("0")
    return digits[-10:]


# --- Dataclasses ----------------------------------------------------------------


@dataclass
class PlaceData:
    """Un resultado de Google Places (Text Search, field mask mínima).

    `rubro` y `localidad` no vienen de Places: los completa quien busca, desde el
    `SearchTarget` que originó la búsqueda.
    """

    place_id: str
    nombre: str
    direccion: str = ""
    telefono: str = ""
    web: str = ""
    rating: float | None = None
    user_rating_count: int | None = None
    types: list[str] = field(default_factory=list)
    rubro: str = ""
    localidad: str = ""

    @property
    def maps_url(self) -> str:
        return maps_url_for(self.place_id)


def maps_url_for(place_id: str | None) -> str:
    """Link a Google Maps de un `place_id` ("" si no hay), con el id codificado para URL: va dentro
    de links Markdown de Telegram y sale del scraping (un `)` o un espacio rompían el link)."""
    if not place_id:
        return ""
    return f"https://www.google.com/maps/place/?q=place_id:{quote(place_id, safe='')}"


@dataclass
class Lead:
    """Un comercio en el CRM. `id` lo asigna el repositorio."""

    id: int
    nombre: str
    status: LeadStatus = LeadStatus.NUEVO
    place_id: str | None = None  # None para leads manuales / de voz
    rubro: str = ""
    localidad: str = ""
    direccion: str = ""
    telefono: str = ""
    web: str = ""
    rating: float | None = None
    user_rating_count: int | None = None
    types: list[str] = field(default_factory=list)
    web_check: dict[str, Any] = field(default_factory=dict)  # 1.D3; {"exists": False} sin web
    score: int | None = None  # 0–100, None hasta que lo puntúe la IA
    motivo: str = ""
    servicio_sugerido: ServiceKind | None = None
    next_action_at: datetime | None = None
    source: LeadSource = LeadSource.PLACES
    created_at: datetime | None = None
    updated_at: datetime | None = None
    refreshed_at: datetime | None = None  # último dato traído de Places (1.D4)
    instagram: str = ""  # usuario normalizado (sin "@"); "" si no se cargó (5.0)
    brand_profile: dict[str, Any] = field(default_factory=dict)  # BrandProfile.to_dict(); {} = sin analizar

    @property
    def maps_url(self) -> str:
        return maps_url_for(self.place_id)


@dataclass
class LeadScore:
    """Salida de la puntuación de un lead (1.I2)."""

    lead_id: int
    score: int
    motivo: str
    servicio_sugerido: ServiceKind

    def __post_init__(self) -> None:
        if not isinstance(self.score, int) or not 0 <= self.score <= 100:
            raise ValueError(f"score tiene que ser int entre 0 y 100: {self.score!r}")
        self.servicio_sugerido = ServiceKind(self.servicio_sugerido)


@dataclass
class Interaction:
    """Una entrada del historial de un lead. `extra` guarda datos libres (JSON)."""

    id: int
    lead_id: int
    kind: InteractionKind
    text: str
    created_at: datetime
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class Button:
    """Botón inline de Telegram: exactamente uno de `callback_data` o `url`.

    `url` admite `https://`, `tel:` y `https://wa.me/...`.
    `callback_data` tiene que entrar en 64 bytes (límite de Telegram).
    """

    text: str
    callback_data: str | None = None
    url: str | None = None

    def __post_init__(self) -> None:
        if (self.callback_data is None) == (self.url is None):
            raise ValueError("Button necesita exactamente uno de callback_data o url")
        if self.callback_data is not None and len(self.callback_data.encode()) > 64:
            raise ValueError("callback_data supera 64 bytes")


# Filas de botones: cada lista interna es una fila del teclado inline.
ButtonRows = list[list[Button]]


@dataclass
class SentMessage:
    """Lo que devuelve/registra un Notifier por cada mensaje enviado."""

    message_id: int
    text: str
    buttons: ButtonRows | None = None
    urgent: bool = False
    call_link: str | None = None


@dataclass
class Item:
    """Un elemento del contexto personal (página de Notion o evento de calendario)."""

    titulo: str
    base: str  # "Académico", "Compromisos y agenda", "Trabajo", "Ideas", "Calendario", ...
    fecha: datetime | None = None
    todo_el_dia: bool = False
    estado: str = ""
    notas: str = ""
    url: str = ""
    id: str = ""


@dataclass
class Call:
    """Una llamada de voz terminada (Vapi, 2.V3)."""

    id: int
    vapi_call_id: str
    duracion_seg: int
    costo_usd: Decimal
    resultado: str = ""  # "derivado_ahora" | "callback_agendado" | "abandono" | "sin_datos"
    resumen: str = ""
    lead_id: int | None = None
    transcript_url: str = ""
    nombre: str = ""
    telefono: str = ""
    callback_pendiente: bool = False  # hay que devolverle la llamada
    created_at: datetime | None = None


@dataclass
class GeneratedContent:
    """Salida de `LLMClient.generate_content` (3.I1)."""

    content: dict[str, Any]
    model: str  # alias usado: "sonnet" o "haiku"
    economico: bool = False  # True si cayó a Haiku por presupuesto


@dataclass
class GeneratedHtml:
    """Salida de `LLMClient.generate_landing_html` (8.0): una landing completa en un `index.html`."""

    html: str
    model: str = "sonnet"
    usd: float = 0.0  # costo real trackeado


# Aviso que va al final del Markdown cuando el plan se cortó por `max_tokens` (9.I2).
AVISO_PLAN_TRUNCADO = '> ⚠️ Este plan se cortó por largo: faltan secciones. Usá "Regenerar plan" en el admin.'
# Comienzo del aviso que va debajo del título cuando los bloques de código del plan traen
# comandos, instalaciones o links: se copian a Claude Code y la consulta es texto no confiable.
AVISO_PLAN_REVISAR = "> ⚠️ Revisar antes de copiar los prompts: traen comandos, instalaciones o links"

_BLOQUE_CODIGO = re.compile(r"^[ \t]*```[^\n]*\n(.*?)(?:^[ \t]*```[^\n]*$|\Z)", re.S | re.M)
_RIESGO = re.compile(
    r"https?://[^\s`'\"<>()\[\]{}|]+"
    r"|\b(?:curl|wget|bash|npx|base64)\b"
    r"|\bsh\s+-c\b"
    r"|\bpip3?\s+install\b"
    r"|\bnpm\s+(?:install|i)\b",
    re.IGNORECASE,
)


def riesgos_en_codigo(codigo: str, instagram: str = "") -> list[str]:
    """Comandos, instalaciones y links de un bloque de código, en orden y sin repetir.

    El link al `instagram` ya validado de la consulta (`[A-Za-z0-9._]`) no cuenta."""
    perfil = re.compile(rf"https?://(?:www\.)?instagram\.com/{re.escape(instagram)}/?", re.I) if instagram else None
    hallados: list[str] = []
    for m in _RIESGO.finditer(codigo or ""):
        texto = m.group(0)
        if texto[:4].lower() == "http":
            texto = texto.rstrip(".,;:!?")
            if perfil and perfil.fullmatch(texto):
                continue
        else:
            texto = " ".join(texto.lower().split())
        if texto not in hallados:
            hallados.append(texto)
    return hallados


def comandos_a_revisar(markdown: str, instagram: str = "") -> list[str]:
    """`riesgos_en_codigo` de todos los bloques con vallas del Markdown (lo que se copia con un
    botón); lo que está fuera de los bloques no cuenta."""
    hallados: list[str] = []
    for bloque in _BLOQUE_CODIGO.findall(markdown or ""):
        hallados += [h for h in riesgos_en_codigo(bloque, instagram) if h not in hallados]
    return hallados


@dataclass
class WorkPlan:
    """Salida de `LLMClient.generate_work_plan` (9.0): plan de trabajo en Markdown para una consulta.

    `truncado` (9.I2): `True` si el modelo se cortó por `max_tokens`; el `markdown` termina
    entonces con `AVISO_PLAN_TRUNCADO`. `revisar`: `True` si `comandos_a_revisar` encontró algo;
    el `markdown` lleva entonces `AVISO_PLAN_REVISAR` debajo del título."""

    markdown: str
    titulo: str
    model: str = "sonnet"
    usd: float = 0.0  # costo real trackeado
    truncado: bool = False
    revisar: bool = False


@dataclass
class GuionPieza:
    """Salida de `LLMClient.generate_guion` (12.0): guion JSON de un reel o carrusel.

    `data` ya viene como dict; lo valida quien llama con `core.contracts.guion.validar_guion`."""

    data: dict[str, Any]
    model: str = "sonnet"
    usd: float = 0.0  # costo real trackeado


@dataclass
class IdeasPropuestas:
    """Salida de `LLMClient.proponer_ideas` (agente de marketing): ideas para el banco.

    Cada idea es un dict `{idea, pilar, formato, objetivo, tema, por_que}`; la valida quien llama
    con `core.contracts.ideas.validar_idea`."""

    ideas: list[dict[str, Any]]
    model: str = "haiku"
    usd: float = 0.0  # costo real trackeado


@dataclass
class Deliverable:
    """Un borrador armado por la Fábrica (3.F4)."""

    id: int
    lead_id: int
    kind: ServiceKind
    estado: DeliverableStatus = DeliverableStatus.BORRADOR
    preview_url: str = ""
    content: dict[str, Any] = field(default_factory=dict)
    campos_completar: list[str] = field(default_factory=list)  # rutas con "[COMPLETAR]"
    modelo_economico: bool = False
    error: str = ""  # por qué no hay preview (validación, compilación, Cloudflare, credenciales)
    build_path: str = ""  # carpeta del build o JSON renderizado (bot, recepcionista)
    created_at: datetime | None = None
    nota: str = ""  # aviso que no es error (ej. landing a medida fallida -> plantilla de respaldo)


# --- Instagram y perfil de marca (Fase 5) ----------------------------------------

_HEX_COLOR = re.compile(r"#[0-9A-Fa-f]{6}")


@dataclass
class InstagramPost:
    """Un post público de Instagram: la imagen (URL) y su texto."""

    imagen_url: str
    caption: str = ""


@dataclass
class InstagramProfile:
    """Perfil público de Instagram tal como lo devuelve `InstagramSource.fetch`."""

    usuario: str
    bio: str = ""
    seguidores: int | None = None
    posts: list[InstagramPost] = field(default_factory=list)


def _str_list(value: Any, name: str) -> list[str]:
    if not isinstance(value, (list, tuple)) or not all(isinstance(x, str) for x in value):
        raise ValueError(f"{name} tiene que ser una lista de strings: {value!r}")
    return list(value)


def _index_list(value: Any, name: str) -> list[int]:
    """Lista de índices >= 0 sin repetir (orden de aparición). Acepta int, float entero
    y str numérico; `ValueError` con cualquier otra cosa (bool incluido)."""
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"{name} tiene que ser una lista de enteros >= 0: {value!r}")
    out: list[int] = []
    for item in value:
        if isinstance(item, bool):
            raise ValueError(f"{name}: índice inválido {item!r}")
        if isinstance(item, str) and item.strip().isdigit():
            item = int(item)
        elif isinstance(item, float) and item.is_integer():
            item = int(item)
        if not isinstance(item, int) or item < 0:
            raise ValueError(f"{name}: índice inválido {item!r}")
        if item not in out:
            out.append(item)
    return out


@dataclass
class BrandProfile:
    """Identidad de marca de un comercio, deducida por la IA de su Instagram (5.I1).

    `paleta`: colores `#RRGGBB` (se normalizan a mayúsculas). Se guarda en
    `Lead.brand_profile` con `to_dict()` y se reconstruye con `from_dict()`.
    """

    paleta: list[str] = field(default_factory=list)
    estilo_fotos: str = ""
    tono: str = ""
    destacados: list[str] = field(default_factory=list)
    palabras_clave: list[str] = field(default_factory=list)
    # 6.0: índices (base 0) de las fotos de Instagram aptas para una web (fotos reales
    # del lugar, producto o gente; sin flyers ni gráficos con mucho texto).
    fotos_utiles: list[int] = field(default_factory=list)

    def __post_init__(self) -> None:
        colores = _str_list(self.paleta, "paleta")
        for color in colores:
            if not _HEX_COLOR.fullmatch(color):
                raise ValueError(f"color inválido (se espera #RRGGBB): {color!r}")
        self.paleta = [c.upper() for c in colores]
        if not isinstance(self.estilo_fotos, str) or not isinstance(self.tono, str):
            raise ValueError("estilo_fotos y tono tienen que ser str")
        self.destacados = _str_list(self.destacados, "destacados")
        self.palabras_clave = _str_list(self.palabras_clave, "palabras_clave")
        self.fotos_utiles = _index_list(self.fotos_utiles, "fotos_utiles")

    def to_dict(self) -> dict[str, Any]:
        return {
            "paleta": list(self.paleta),
            "estilo_fotos": self.estilo_fotos,
            "tono": self.tono,
            "destacados": list(self.destacados),
            "palabras_clave": list(self.palabras_clave),
            "fotos_utiles": list(self.fotos_utiles),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BrandProfile":
        """Reconstruye desde `to_dict()`. Ignora claves desconocidas, tolera faltantes
        y valida igual que el constructor (`ValueError`)."""
        known = ("paleta", "estilo_fotos", "tono", "destacados", "palabras_clave", "fotos_utiles")
        return cls(**{k: data[k] for k in known if k in data})
