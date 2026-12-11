"""Dossier de los mejores leads (13.I1): prompt, mensaje, validación y costos.

Python puro (sin Django ni SDK). Lo usa `AnthropicLLMClient.investigar_lead`; lo orquesta
`apps.leads.demos`. Las demos (landing y bot) se sacaron el 2026-12-07: Ulises las diseña a mano
con Claude a partir del brief del panel (`apps.leads.brief`).

- Dossier: Haiku con la herramienta de servidor `web_search` (como mucho `max_busquedas`
  búsquedas, ubicación aproximada Córdoba). La respuesta trae el JSON dentro de
  `<dossier>...</dossier>`; se valida con pydantic.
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

DOSSIER_CONCEPTO = "dossier_lead"
CONCEPTOS = (DOSSIER_CONCEPTO, "dossier_busquedas")

DOSSIER_MAX_TOKENS = 4500  # con el plan de abordaje (2026-12-11) la salida es más larga
# Contexto que suman las búsquedas (resultados que entran como input), peor caso por búsqueda.
TOKENS_POR_BUSQUEDA = 6000
USD_POR_BUSQUEDA = Decimal("0.01")  # USD 10 cada 1.000 búsquedas (precio de la API)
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


def _corto(value: Any, n: int) -> str:
    return str(value or "").strip()[:n]


class Senal(BaseModel):
    """Algo concreto que se vio del comercio y sirve para la charla (con de dónde salió)."""

    model_config = ConfigDict(extra="ignore")
    texto: str = Field(min_length=1, max_length=400)
    fuente: str = Field(default="", max_length=500)


class Objecion(BaseModel):
    model_config = ConfigDict(extra="ignore")
    objecion: str = Field(min_length=1, max_length=300)
    respuesta: str = Field(default="", max_length=500)


class Abordaje(BaseModel):
    """Plan para la primera visita (2026-12-11): lo difícil es captar la atención, no la demo."""

    model_config = ConfigDict(extra="ignore")
    decisor: str = Field(default="", max_length=400)
    senales: list[Senal] = Field(default_factory=list, max_length=5)
    gancho: str = Field(default="", max_length=600)
    guion: str = Field(default="", max_length=1200)
    preguntas: list[str] = Field(default_factory=list, max_length=4)
    no_decir: list[str] = Field(default_factory=list, max_length=4)
    cuando_ir: str = Field(default="", max_length=400)
    objeciones: list[Objecion] = Field(default_factory=list, max_length=4)
    paso_siguiente: str = Field(default="", max_length=400)

    @field_validator("decisor", "cuando_ir", "paso_siguiente", mode="before")
    @classmethod
    def _textos(cls, value: Any) -> Any:
        return _corto(value, 400)

    @field_validator("gancho", mode="before")
    @classmethod
    def _gancho(cls, value: Any) -> Any:
        return _corto(value, 600)

    @field_validator("guion", mode="before")
    @classmethod
    def _guion(cls, value: Any) -> Any:
        return _corto(value, 1200)

    @field_validator("preguntas", "no_decir", mode="before")
    @classmethod
    def _listas(cls, value: Any) -> Any:
        return [_corto(v, 300) for v in value or [] if str(v or "").strip()][:4]

    @field_validator("senales", "objeciones", mode="before")
    @classmethod
    def _recortar(cls, value: Any) -> Any:
        return list(value or [])[:5]


class Dossier(BaseModel):
    model_config = ConfigDict(extra="ignore")
    resumen: str = Field(min_length=1, max_length=1200)
    dolores: list[Dolor] = Field(default_factory=list, max_length=6)
    necesidad: Necesidad
    por_que: str = Field(default="", max_length=600)
    objeciones: list[str] = Field(default_factory=list, max_length=5)
    apertura: str = Field(default="", max_length=400)
    datos_para_demo: dict[str, Any] = Field(default_factory=dict)
    abordaje: Abordaje | None = None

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
        dossier = Dossier.model_validate(data)
    except (ValueError, ValidationError) as exc:
        raise DossierInvalido(f"dossier inválido: {exc}"[:300]) from None
    out = dossier.model_dump()
    plan = out.get("abordaje") or {}
    out["abordaje"] = plan
    # Compatibilidad: el brief y avisos viejos leen `objeciones` (texto) y `apertura`.
    if plan and not out["objeciones"]:
        out["objeciones"] = [
            (o["objecion"] + (f" → {o['respuesta']}" if o.get("respuesta") else ""))[:400]
            for o in plan.get("objeciones") or []
        ][:5]
    if plan and not out["apertura"]:
        out["apertura"] = (plan.get("gancho") or "")[:400]
    return out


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
