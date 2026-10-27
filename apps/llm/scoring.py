"""Puntuación de leads (1.I2): prompt versionado, payload por lead y validación.

Python puro (sin Django ni SDK). Lo usa `AnthropicLLMClient.score_leads_batch` /
`collect_batch`.

- El system prompt vive en `apps/llm/prompts/score_lead.md`, con encabezado
  ``---\\nversion: N\\n---``. El encabezado no se manda al modelo; la versión va a
  `ApiCost.metadata["prompt_version"]`.
- El mensaje de usuario es el JSON del lead, solo con lo necesario para puntuar
  (sin teléfono, dirección ni place_id).
- La respuesta se parsea tolerante (```json fences, texto alrededor del objeto) y se
  valida con pydantic.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError, field_validator

from core.contracts.types import Lead, LeadScore, ServiceKind

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
SCORE_PROMPT = "score_lead"
SCORE_MAX_TOKENS = 300  # JSON de una línea; con motivo de hasta 400 caracteres (~150 tokens) 200 quedaba justo
SCORE_CONCEPTO = "score_leads"
MOTIVO_MAX = 400

CUSTOM_ID_PREFIX = "lead-"
_CUSTOM_ID_RE = re.compile(r"^lead-(\d+)$")
_HEADER_RE = re.compile(r"\A---\s*\n(?P<header>.*?)\n---\s*\n", re.S)
_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.S | re.I)


# --- prompt ---------------------------------------------------------------------


@dataclass(frozen=True)
class Prompt:
    name: str
    version: int
    text: str


@lru_cache
def load_prompt(name: str = SCORE_PROMPT) -> Prompt:
    """Lee `prompts/<name>.md`. Exige encabezado con `version: <int>`."""
    raw = (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8")
    match = _HEADER_RE.match(raw)
    if not match:
        raise ValueError(f"el prompt {name!r} no tiene encabezado '---' con version")
    header = dict(
        line.split(":", 1) for line in match.group("header").splitlines() if ":" in line
    )
    try:
        version = int(header["version"].strip())
    except (KeyError, ValueError):
        raise ValueError(f"el prompt {name!r} no tiene 'version: <int>' en el encabezado") from None
    return Prompt(name=name, version=version, text=raw[match.end():].strip())


# --- request --------------------------------------------------------------------


def custom_id_for(lead: Lead) -> str:
    return f"{CUSTOM_ID_PREFIX}{lead.id}"


def lead_id_from(custom_id: str) -> int | None:
    match = _CUSTOM_ID_RE.match(custom_id or "")
    return int(match.group(1)) if match else None


def lead_payload(lead: Lead) -> dict[str, Any]:
    """Datos del lead que ve el modelo. Sin `web_check` y sin `web` se asume sin web;
    con `web` pero sin chequear se marca `chequeada: false`."""
    web_check = dict(lead.web_check or {})
    if not web_check:
        web_check = {"exists": True, "chequeada": False} if lead.web else {"exists": False}
    return {
        "nombre": lead.nombre,
        "rubro": lead.rubro,
        "localidad": lead.localidad,
        "rating": lead.rating,
        "cantidad_resenas": lead.user_rating_count,
        "types": list(lead.types or []),
        "web_check": web_check,
    }


def lead_message(lead: Lead) -> str:
    return json.dumps(lead_payload(lead), ensure_ascii=False, sort_keys=True, default=str)


# --- respuesta ------------------------------------------------------------------


class ScoreOutput(BaseModel):
    """Salida estricta del modelo. Campos extra se ignoran."""

    model_config = ConfigDict(extra="ignore")

    score: StrictInt = Field(ge=0, le=100)
    motivo: str = Field(min_length=1, max_length=MOTIVO_MAX)
    servicio_sugerido: ServiceKind

    @field_validator("motivo", mode="before")
    @classmethod
    def _una_linea(cls, value: Any) -> Any:
        if isinstance(value, str):
            return " ".join(value.split())  # colapsa saltos de línea y espacios
        return value


class InvalidScore(ValueError):
    """La respuesta del modelo no es un JSON válido según `ScoreOutput`."""


def extract_json(text: str) -> Any:
    """Parsea el objeto JSON de la respuesta, tolerando ```json fences y texto
    alrededor. Lanza `InvalidScore`."""
    candidate = (text or "").strip()
    fence = _FENCE_RE.search(candidate)
    if fence:
        candidate = fence.group(1).strip()
    start, end = candidate.find("{"), candidate.rfind("}")
    if start == -1 or end < start:
        raise InvalidScore(f"no hay objeto JSON en la respuesta: {text[:80]!r}")
    try:
        return json.loads(candidate[start : end + 1])
    except json.JSONDecodeError as exc:
        raise InvalidScore(f"JSON inválido: {exc}") from None


def parse_score(lead_id: int, text: str) -> LeadScore:
    """`LeadScore` desde el texto de la respuesta. Lanza `InvalidScore`."""
    data = extract_json(text)
    if not isinstance(data, dict):
        raise InvalidScore("la respuesta no es un objeto JSON")
    try:
        out = ScoreOutput.model_validate(data)
    except ValidationError as exc:
        errors = "; ".join(
            f"{'.'.join(map(str, e['loc'])) or '-'}: {e['msg']}" for e in exc.errors()
        )
        raise InvalidScore(errors) from None
    return LeadScore(
        lead_id=lead_id,
        score=out.score,
        motivo=out.motivo,
        servicio_sugerido=out.servicio_sugerido,
    )
