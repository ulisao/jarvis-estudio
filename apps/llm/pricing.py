"""Precios de Claude por alias y cálculo de costo a partir de `usage` (tarea 1.I1).

Python puro (sin Django ni SDK). Precios en USD por millón de tokens, del doc de
Fase 1: Haiku 1/5, Sonnet 2/10. Si Anthropic cambia precios, se tocan solo acá.

Reglas (las de la API de Anthropic):

- `input_tokens` de `usage` **no** incluye los tokens de caché: se cobran aparte.
- Escritura de caché (`cache_creation_input_tokens`): 1,25x el precio de input
  (caché `ephemeral` de 5 minutos).
- Lectura de caché (`cache_read_input_tokens`): 0,1x el precio de input.
- Batch API: 50% de todo (input, output y caché).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

ModelAlias = Literal["haiku", "sonnet"]

MODEL_IDS: dict[str, str] = {
    "haiku": "claude-haiku-4-5",
    "sonnet": "claude-sonnet-5",
}

MILLION = Decimal(1_000_000)
CACHE_WRITE_MULT = Decimal("1.25")
CACHE_READ_MULT = Decimal("0.1")
BATCH_MULT = Decimal("0.5")
QUANT = Decimal("0.000001")


@dataclass(frozen=True)
class ModelPrice:
    """USD por millón de tokens."""

    input: Decimal
    output: Decimal

    @property
    def cache_write(self) -> Decimal:
        return self.input * CACHE_WRITE_MULT

    @property
    def cache_read(self) -> Decimal:
        return self.input * CACHE_READ_MULT


PRICES: dict[str, ModelPrice] = {
    "haiku": ModelPrice(input=Decimal("1"), output=Decimal("5")),
    "sonnet": ModelPrice(input=Decimal("2"), output=Decimal("10")),
}


def price_for(alias: str) -> ModelPrice:
    try:
        return PRICES[alias]
    except KeyError:
        raise ValueError(f"modelo desconocido: {alias!r}; usar uno de {', '.join(PRICES)}") from None


def model_id(alias: str) -> str:
    price_for(alias)  # valida el alias
    return MODEL_IDS[alias]


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0

    @classmethod
    def from_usage(cls, usage: Any) -> "TokenUsage":
        """Desde `message.usage` del SDK (u objeto/dict con los mismos campos).
        Los campos de caché pueden venir `None`."""

        def get(name: str) -> int:
            value = usage.get(name) if isinstance(usage, dict) else getattr(usage, name, None)
            return int(value or 0)

        return cls(
            input_tokens=get("input_tokens"),
            output_tokens=get("output_tokens"),
            cache_write_tokens=get("cache_creation_input_tokens"),
            cache_read_tokens=get("cache_read_input_tokens"),
        )

    def as_metadata(self) -> dict[str, int]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_write": self.cache_write_tokens,
            "cache_read": self.cache_read_tokens,
        }


def cost_usd(alias: str, usage: TokenUsage, *, batch: bool = False) -> Decimal:
    """Costo en USD (Decimal, 6 decimales, redondeo half-up)."""
    p = price_for(alias)
    total = (
        usage.input_tokens * p.input
        + usage.output_tokens * p.output
        + usage.cache_write_tokens * p.cache_write
        + usage.cache_read_tokens * p.cache_read
    ) / MILLION
    if batch:
        total *= BATCH_MULT
    return total.quantize(QUANT, rounding=ROUND_HALF_UP)
