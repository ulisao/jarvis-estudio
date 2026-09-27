"""Estimación de tokens y costo **antes** de llamar, para `core.costs.allow()` (1.I1).

Heurística por caracteres, sin red (``messages.count_tokens`` sería una llamada más
por cada llamada; no vale la pena para montos de milésimas de dólar):

- ``ceil(caracteres / 3)`` tokens por texto. El tokenizer de Claude da ~3,5–4
  caracteres por token en español; 3 sobreestima a propósito.
- ``+ 16`` tokens de overhead por mensaje/bloque (roles, separadores).
- La salida se estima como ``max_tokens`` completo (peor caso).
- El system prompt se cobra como escritura de caché (1,25x), el peor caso cuando
  hay prompt caching.

Así el estimado queda por encima del costo real y `allow()` corta antes de pasarse.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from decimal import Decimal

from .pricing import TokenUsage, cost_usd

CHARS_PER_TOKEN = 3
OVERHEAD_TOKENS = 16


def estimate_tokens(text: str | None) -> int:
    """Tokens estimados de un texto (0 si está vacío)."""
    if not text:
        return 0
    return math.ceil(len(text) / CHARS_PER_TOKEN) + OVERHEAD_TOKENS


def estimate_cost_usd(
    alias: str,
    prompts: str | Iterable[str],
    *,
    max_tokens: int,
    system: str | None = None,
    batch: bool = False,
) -> Decimal:
    """Costo estimado (peor caso) de una llamada, o de un batch si `prompts` es una
    lista (un request por prompt, cada uno con el mismo `system` y `max_tokens`)."""
    items = [prompts] if isinstance(prompts, str) else list(prompts)
    system_tokens = estimate_tokens(system)
    usage = TokenUsage(
        input_tokens=sum(estimate_tokens(p) or OVERHEAD_TOKENS for p in items),
        output_tokens=max_tokens * len(items),
        cache_write_tokens=system_tokens * len(items),
    )
    return cost_usd(alias, usage, batch=batch)
