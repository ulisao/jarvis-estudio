"""`LLMClient` real sobre el SDK oficial de Anthropic, con presupuesto (tarea 1.I1).

Registrar en `JARVIS_PORTS`: ``"llm_client": "apps.llm.client.AnthropicLLMClient"``.

Flujo de cada llamada:

1. Se elige el modelo con `choose_model`: `costs.allow("anthropic:<alias>", estimado)`.
   `sonnet` sin presupuesto cae a `haiku` (se loguea); `haiku` sin presupuesto lanza
   `BudgetExceeded`. El estimado sale de `apps.llm.tokens` (peor caso).
2. Llamada al SDK. Si la API falla, la excepción del SDK sube y **no** se registra costo.
3. `costs.track(...)` con el costo real calculado desde `message.usage`.

Prompt caching: `system` va como bloque de texto con ``cache_control: ephemeral``.
Si el system es más corto que el mínimo cacheable del modelo, la API no cachea y
no da error (se cobra como input normal).

`score_leads_batch` / `collect_batch` (1.I2) y `generate_content` (3.I1) todavía no
están: lanzan `NotImplementedError`. La base para ellos: `choose_model`,
`message_params` (sirve tal cual como `params` de un request de Batch API) y
`track_usage(..., batch=True)`.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from decimal import Decimal
from typing import Any

from core import costs
from core.contracts.ports import BudgetExceeded
from core.contracts.types import GeneratedContent, Lead, LeadScore, ServiceKind

from .pricing import ModelAlias, TokenUsage, cost_usd, model_id, price_for
from .tokens import estimate_cost_usd

logger = logging.getLogger(__name__)


class LLMNotConfigured(RuntimeError):
    """Falta `ANTHROPIC_API_KEY` y no se inyectó un cliente."""


def budget_key(alias: str) -> str:
    price_for(alias)
    return f"anthropic:{alias}"


class AnthropicLLMClient:
    """Implementación de `core.contracts.ports.LLMClient`.

    `client`: un `anthropic.Anthropic` (o un doble con `.messages.create`). Si es
    `None`, se crea perezoso con `settings.ANTHROPIC_API_KEY` en el primer uso.
    """

    def __init__(self, client: Any = None) -> None:
        self._client = client

    # --- infraestructura (base para 1.I2 y 3.I1) ---------------------------------

    @property
    def sdk(self) -> Any:
        if self._client is None:
            from django.conf import settings

            api_key = getattr(settings, "ANTHROPIC_API_KEY", "")
            if not api_key:
                raise LLMNotConfigured("falta ANTHROPIC_API_KEY en .env")
            import anthropic

            self._client = anthropic.Anthropic(api_key=api_key)
        return self._client

    def choose_model(
        self, requested: ModelAlias, estimate: Callable[[ModelAlias], Decimal]
    ) -> ModelAlias:
        """Alias que se puede usar según `core.costs`. `estimate(alias)` da el costo
        estimado en USD con ese modelo."""
        price_for(requested)
        if requested == "sonnet":
            est = estimate("sonnet")
            if costs.allow(budget_key("sonnet"), est):
                return "sonnet"
            logger.warning(
                "Presupuesto de Sonnet agotado (estimado USD %s): se usa Haiku", est
            )
        est = estimate("haiku")
        if not costs.allow(budget_key("haiku"), est):
            raise BudgetExceeded(f"sin presupuesto ni para Haiku (estimado USD {est})")
        return "haiku"

    @staticmethod
    def message_params(
        alias: str, prompt: str, *, max_tokens: int, system: str | None = None
    ) -> dict[str, Any]:
        """Kwargs de `messages.create` (y `params` de un request de Batch API)."""
        params: dict[str, Any] = {
            "model": model_id(alias),
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system:
            params["system"] = [
                {"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}
            ]
        return params

    @staticmethod
    def track_usage(
        alias: str, concepto: str, usage: Any, *, batch: bool = False, **extra: Any
    ) -> Decimal:
        """Registra en `core.costs` el costo real de un `usage` y lo devuelve."""
        tokens = usage if isinstance(usage, TokenUsage) else TokenUsage.from_usage(usage)
        usd = cost_usd(alias, tokens, batch=batch)
        meta: dict[str, Any] = {**tokens.as_metadata(), "modelo": alias, "model_id": model_id(alias)}
        if batch:
            meta["batch"] = True
        meta.update(extra)
        costs.track(budget_key(alias), concepto, usd, **meta)
        return usd

    @staticmethod
    def text_of(message: Any) -> str:
        return "".join(
            getattr(block, "text", "")
            for block in (getattr(message, "content", None) or [])
            if getattr(block, "type", None) == "text"
        )

    # --- LLMClient ---------------------------------------------------------------

    def complete(
        self,
        prompt: str,
        model: ModelAlias = "haiku",
        max_tokens: int = 1024,
        system: str | None = None,
        *,
        concepto: str = "complete",
    ) -> str:
        sdk = self.sdk  # sin clave falla antes de tocar el presupuesto
        alias = self.choose_model(
            model,
            lambda a: estimate_cost_usd(a, prompt, max_tokens=max_tokens, system=system),
        )
        message = sdk.messages.create(
            **self.message_params(alias, prompt, max_tokens=max_tokens, system=system)
        )
        extra = {"solicitado": model} if alias != model else {}
        self.track_usage(alias, concepto, message.usage, **extra)
        return self.text_of(message)

    def score_leads_batch(self, leads: list[Lead]) -> str:
        raise NotImplementedError("score_leads_batch: tarea 1.I2")

    def collect_batch(self, batch_id: str) -> list[LeadScore]:
        raise NotImplementedError("collect_batch: tarea 1.I2")

    def generate_content(
        self, kind: ServiceKind, lead_context: dict[str, Any], schema: dict[str, Any]
    ) -> GeneratedContent:
        raise NotImplementedError("generate_content: tarea 3.I1")
