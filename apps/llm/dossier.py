"""Dossier y demo de los mejores leads (13.I1): prompts, mensajes, validación y costos.

Python puro (sin Django ni SDK). Lo usa `AnthropicLLMClient.investigar_lead`,
`generar_demo_landing` y `generar_demo_bot`; lo orquesta `apps.leads.demos`.

- Dossier: Haiku con la herramienta de servidor `web_search` (como mucho `max_busquedas`
  búsquedas, ubicación aproximada Córdoba). La respuesta trae el JSON dentro de
  `<dossier>...</dossier>`; se valida con pydantic.
- Demo de landing: Sonnet devuelve un HTML completo. Las fotos del Instagram del comercio van
  como imágenes y como marcadores `{{FOTO_N}}` que después se reemplazan por data URIs.
- Demo de bot: Haiku con tool use forzado (`demo_bot`).
- Lo que escribe el comercio, su web o una búsqueda es dato: va como JSON dentro de una etiqueta
  que no se puede cerrar desde adentro.
"""

from __future__ import annotations

import json
import re
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .scoring import Prompt, load_prompt
from .tokens import estimate_cost_usd

DOSSIER_PROMPT = "dossier_lead"
LANDING_PROMPT = "demo_landing"
BOT_PROMPT = "demo_bot"

DOSSIER_CONCEPTO = "dossier_lead"
LANDING_CONCEPTO = "demo_landing"
BOT_CONCEPTO = "demo_bot"
CONCEPTOS = (DOSSIER_CONCEPTO, "dossier_busquedas", LANDING_CONCEPTO, BOT_CONCEPTO)

DOSSIER_MAX_TOKENS = 3000
LANDING_MAX_TOKENS = 20000
BOT_MAX_TOKENS = 3000
# Contexto que suman las búsquedas (resultados que entran como input), peor caso por búsqueda.
TOKENS_POR_BUSQUEDA = 6000
USD_POR_BUSQUEDA = Decimal("0.01")  # USD 10 cada 1.000 búsquedas (precio de la API)
TOKENS_POR_FOTO = 1600  # imagen de hasta 1024 px de lado
MAX_FOTOS = 4
MAX_CONTINUACIONES = 2  # `pause_turn` de las herramientas de servidor

WEB_SEARCH_TOOL_TYPE = "web_search_20250305"
USER_LOCATION = {
    "type": "approximate",
    "city": "Marcos Juárez",
    "region": "Córdoba",
    "country": "AR",
    "timezone": "America/Argentina/Cordoba",
}

Necesidad = Literal["landing", "bot_whatsapp", "ecommerce", "ninguno"]
NECESIDADES = ("landing", "bot_whatsapp", "ecommerce", "ninguno")

_DOSSIER_RE = re.compile(r"<dossier>\s*(.*?)\s*</dossier>", re.S | re.I)
_FENCE_RE = re.compile(r"^```(?:html)?\s*(.*?)```\s*$", re.S | re.I)
_FOTO_RE = re.compile(r"\{\{FOTO_(\d+)\}\}")


def load(name: str) -> Prompt:
    return load_prompt(name)


def _tagged(tag: str, data: dict[str, Any]) -> str:
    """JSON dentro de `<tag>`; `<`/`>` escapados para que nada lo cierre desde adentro."""
    body = json.dumps(data, ensure_ascii=False, indent=1).replace("<", "\\u003c").replace(">", "\\u003e")
    return f"<{tag}>\n{body}\n</{tag}>"


# --- Dossier --------------------------------------------------------------------


def web_search_tool(max_busquedas: int) -> dict[str, Any]:
    return {
        "type": WEB_SEARCH_TOOL_TYPE,
        "name": "web_search",
        "max_uses": max(1, int(max_busquedas)),
        "user_location": USER_LOCATION,
    }


def dossier_user_message(lead: dict[str, Any]) -> str:
    return _tagged("lead", lead) + "\n\nInvestigá este comercio y devolvé el dossier."


def dossier_estimate(user: str, system: str, max_busquedas: int) -> Decimal:
    extra = " " * (TOKENS_POR_BUSQUEDA * 4 * max_busquedas)  # ~4 caracteres por token
    return estimate_cost_usd(
        "haiku", user + extra, max_tokens=DOSSIER_MAX_TOKENS, system=system
    ) + USD_POR_BUSQUEDA * max_busquedas


class Dolor(BaseModel):
    model_config = ConfigDict(extra="ignore")
    texto: str = Field(min_length=1, max_length=400)
    fuente: str = Field(default="", max_length=500)


class Dossier(BaseModel):
    model_config = ConfigDict(extra="ignore")
    resumen: str = Field(min_length=1, max_length=1200)
    dolores: list[Dolor] = Field(default_factory=list, max_length=6)
    necesidad: Necesidad
    por_que: str = Field(default="", max_length=600)
    objeciones: list[str] = Field(default_factory=list, max_length=5)
    apertura: str = Field(default="", max_length=400)
    datos_para_demo: dict[str, Any] = Field(default_factory=dict)

    @field_validator("necesidad", mode="before")
    @classmethod
    def _necesidad(cls, value: Any) -> Any:
        return str(value or "").strip().lower().replace("-", "").replace(" ", "_")

    @field_validator("objeciones", mode="before")
    @classmethod
    def _objeciones(cls, value: Any) -> Any:
        return [str(v)[:400] for v in value or []][:5]


class DossierInvalido(ValueError):
    pass


def parse_dossier(text: str) -> dict[str, Any]:
    """JSON de `<dossier>` validado. `DossierInvalido` si falta o no valida."""
    matches = _DOSSIER_RE.findall(text or "")
    if not matches:
        raise DossierInvalido("la respuesta no trae <dossier>")
    try:
        data = json.loads(matches[-1])
        return Dossier.model_validate(data).model_dump()
    except (ValueError, ValidationError) as exc:
        raise DossierInvalido(f"dossier inválido: {exc}"[:300]) from None


def fuentes_de(content: list[Any]) -> list[str]:
    """URLs de los resultados de `web_search` de una respuesta (sin repetir, en orden)."""
    urls: list[str] = []
    for block in content or []:
        if getattr(block, "type", None) != "web_search_tool_result":
            continue
        for item in getattr(block, "content", None) or []:
            url = getattr(item, "url", None)
            if isinstance(url, str) and url and url not in urls:
                urls.append(url)
    return urls[:20]


def busquedas_de(usage: Any) -> int:
    server = getattr(usage, "server_tool_use", None)
    n = getattr(server, "web_search_requests", 0) if server is not None else 0
    return int(n or 0)


# --- Demo de landing ------------------------------------------------------------


def landing_user_content(contexto: dict[str, Any], fotos: list[tuple[str, str]]) -> list[dict[str, Any]]:
    """Bloques del mensaje: fotos (`(media_type, base64)`) y el JSON con los marcadores."""
    fotos = fotos[:MAX_FOTOS]
    data = {**contexto, "fotos": [f"{{{{FOTO_{i + 1}}}}}" for i in range(len(fotos))]}
    blocks: list[dict[str, Any]] = [
        {"type": "image", "source": {"type": "base64", "media_type": mt, "data": b64}} for mt, b64 in fotos
    ]
    blocks.append({"type": "text", "text": _tagged("demo", data) + "\n\nArmá la demo de landing."})
    return blocks


def landing_estimate(contexto: dict[str, Any], system: str, n_fotos: int) -> Decimal:
    extra = " " * (TOKENS_POR_FOTO * 4 * min(n_fotos, MAX_FOTOS))
    return estimate_cost_usd(
        "sonnet", json.dumps(contexto, ensure_ascii=False) + extra, max_tokens=LANDING_MAX_TOKENS, system=system
    )


class DemoInvalida(ValueError):
    pass


_PROHIBIDO = (
    (re.compile(r"<script[^>]*\bsrc\s*=", re.I), "script externo"),
    (re.compile(r"<iframe\b", re.I), "iframe"),
    (re.compile(r"<form\b", re.I), "formulario"),
    (re.compile(r"<(?:object|embed|base)\b", re.I), "object/embed/base"),
    (re.compile(r"\[COMPLETAR\]", re.I), "[COMPLETAR]"),
)
_URL_EXTERNA_RE = re.compile(r"""(?:src|href)\s*=\s*["']?(https?:)?//([^/"'\s>]+)""", re.I)
HOSTS_PERMITIDOS = ("fonts.googleapis.com", "fonts.gstatic.com", "wa.me", "api.whatsapp.com", "www.instagram.com", "instagram.com")
MAX_HTML_BYTES = 300_000


def limpiar_html(text: str, n_fotos: int) -> str:
    """HTML de la demo validado. `DemoInvalida` si no es un documento completo o trae algo prohibido."""
    html = (text or "").strip()
    fence = _FENCE_RE.match(html)
    if fence:
        html = fence.group(1).strip()
    if not html.lower().startswith("<!doctype html"):
        raise DemoInvalida("no empieza con <!doctype html>")
    if "</html>" not in html.lower():
        raise DemoInvalida("HTML cortado (sin </html>)")
    if len(html.encode()) > MAX_HTML_BYTES:
        raise DemoInvalida("HTML demasiado grande")
    for regex, que in _PROHIBIDO:
        if regex.search(html):
            raise DemoInvalida(f"trae {que}")
    for match in _URL_EXTERNA_RE.finditer(html):
        host = match.group(2).lower().split(":")[0]
        if not any(host == h or host.endswith("." + h) for h in HOSTS_PERMITIDOS):
            raise DemoInvalida(f"carga recursos de {host}")
    for n in _FOTO_RE.findall(html):
        if not 1 <= int(n) <= n_fotos:
            raise DemoInvalida(f"usa {{{{FOTO_{n}}}}} y hay {n_fotos} fotos")
    return html


def poner_fotos(html: str, data_uris: list[str]) -> str:
    return _FOTO_RE.sub(lambda m: data_uris[int(m.group(1)) - 1], html)


# --- Demo de bot ----------------------------------------------------------------

BOT_TOOL: dict[str, Any] = {
    "name": "demo_bot",
    "description": "Demo de un bot de WhatsApp para el comercio.",
    "input_schema": {
        "type": "object",
        "properties": {
            "nombre_bot": {"type": "string"},
            "saludo": {"type": "string"},
            "preguntas_frecuentes": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"pregunta": {"type": "string"}, "respuesta": {"type": "string"}},
                    "required": ["pregunta", "respuesta"],
                },
            },
            "derivacion": {"type": "string", "description": "Cuándo y cómo pasa a una persona."},
            "conversacion": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "de": {"type": "string", "enum": ["cliente", "bot"]},
                        "texto": {"type": "string"},
                    },
                    "required": ["de", "texto"],
                },
            },
        },
        "required": ["nombre_bot", "saludo", "preguntas_frecuentes", "derivacion", "conversacion"],
    },
}


class Mensaje(BaseModel):
    de: Literal["cliente", "bot"]
    texto: str = Field(min_length=1, max_length=1000)


class Faq(BaseModel):
    pregunta: str = Field(min_length=1, max_length=300)
    respuesta: str = Field(min_length=1, max_length=1000)


class DemoBot(BaseModel):
    model_config = ConfigDict(extra="ignore")
    nombre_bot: str = Field(min_length=1, max_length=80)
    saludo: str = Field(min_length=1, max_length=600)
    preguntas_frecuentes: list[Faq] = Field(min_length=1, max_length=12)
    derivacion: str = Field(default="", max_length=600)
    conversacion: list[Mensaje] = Field(min_length=2, max_length=16)


def bot_user_message(contexto: dict[str, Any]) -> str:
    return _tagged("demo", contexto) + "\n\nArmá la demo del bot."


def bot_estimate(user: str, system: str) -> Decimal:
    return estimate_cost_usd("haiku", user, max_tokens=BOT_MAX_TOKENS, system=system)


def validar_bot(data: dict[str, Any] | None) -> dict[str, Any]:
    if not data:
        raise DemoInvalida("el modelo no usó la herramienta demo_bot")
    try:
        return DemoBot.model_validate(data).model_dump()
    except ValidationError as exc:
        raise DemoInvalida(f"demo de bot inválida: {exc}"[:300]) from None
