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

Puntuación (1.I2): `score_leads_batch` manda un request de Batch API por lead
(Haiku, system = `prompts/score_lead.md`, usuario = JSON del lead; ver
`apps.llm.scoring`) y `collect_batch` valida las respuestas y registra el costo
con precio de Batch.

`generate_content` (3.I1) todavía lanza `NotImplementedError`.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from decimal import Decimal
from typing import Any

from core import costs
from core.contracts.ports import BatchNotReady, BudgetExceeded
from core.contracts.types import GeneratedContent, Lead, LeadScore, ServiceKind

from . import scoring
from .pricing import MODEL_IDS, ModelAlias, TokenUsage, cost_usd, model_id, price_for
from .tokens import estimate_cost_usd

logger = logging.getLogger(__name__)


class LLMNotConfigured(RuntimeError):
    """Falta `ANTHROPIC_API_KEY` y no se inyectó un cliente."""


def budget_key(alias: str) -> str:
    price_for(alias)
    return f"anthropic:{alias}"


def _alias_of(model: str) -> str:
    """Alias desde el `model` de una respuesta (acepta ids con fecha). Default haiku."""
    for alias, mid in MODEL_IDS.items():
        if model and model.startswith(mid):
            return alias
    return "haiku"


def _add_usage(a: TokenUsage | None, b: TokenUsage) -> TokenUsage:
    if a is None:
        return b
    return TokenUsage(
        input_tokens=a.input_tokens + b.input_tokens,
        output_tokens=a.output_tokens + b.output_tokens,
        cache_write_tokens=a.cache_write_tokens + b.cache_write_tokens,
        cache_read_tokens=a.cache_read_tokens + b.cache_read_tokens,
    )


def _batch_already_tracked(batch_id: str) -> bool:
    from core.costs.models import ApiCost

    return ApiCost.objects.filter(
        proveedor="anthropic", concepto=scoring.SCORE_CONCEPTO, metadata__batch_id=batch_id
    ).exists()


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
        """Manda un batch (Batch API, Haiku) con un request por lead y devuelve el
        `batch_id`. `custom_id = "lead-<id>"`; ids repetidos se mandan una vez.
        Lanza `ValueError` sin leads y `BudgetExceeded` sin presupuesto."""
        unique = list({lead.id: lead for lead in leads}.values())
        if not unique:
            raise ValueError("score_leads_batch: no hay leads para puntuar")
        sdk = self.sdk
        prompt = scoring.load_prompt()
        messages = [scoring.lead_message(lead) for lead in unique]
        alias = self.choose_model(
            "haiku",
            lambda a: estimate_cost_usd(
                a, messages, max_tokens=scoring.SCORE_MAX_TOKENS, system=prompt.text, batch=True
            ),
        )
        requests = [
            {
                "custom_id": scoring.custom_id_for(lead),
                "params": self.message_params(
                    alias, text, max_tokens=scoring.SCORE_MAX_TOKENS, system=prompt.text
                ),
            }
            for lead, text in zip(unique, messages)
        ]
        batch = sdk.messages.batches.create(requests=requests)
        logger.info(
            "Batch de puntuación %s: %d leads, %s, prompt v%d",
            batch.id, len(requests), alias, prompt.version,
        )
        return batch.id

    def collect_batch(self, batch_id: str) -> list[LeadScore]:
        """Scores válidos del batch. Lanza `BatchNotReady` si no terminó.

        Registra en `core.costs` los tokens de todas las respuestas `succeeded`
        (válidas o no: se pagan igual), una fila por batch y modelo, con precio de
        Batch. Llamarlo dos veces no registra dos veces. Respuestas `errored`,
        `expired`, `canceled` o inválidas se descartan y se loguean."""
        sdk = self.sdk
        batch = sdk.messages.batches.retrieve(batch_id)
        if batch.processing_status != "ended":
            raise BatchNotReady(f"{batch_id}: {batch.processing_status}")

        prompt = scoring.load_prompt()
        usage_by_alias: dict[str, TokenUsage] = {}
        count_by_alias: dict[str, int] = {}
        scores: list[LeadScore] = []
        discarded: dict[str, int] = {}

        def discard(kind: str, custom_id: str, why: str) -> None:
            discarded[kind] = discarded.get(kind, 0) + 1
            logger.warning("Batch %s, %s descartado (%s): %s", batch_id, custom_id, kind, why)

        for item in sdk.messages.batches.results(batch_id):
            result = item.result
            if result.type != "succeeded":
                error = getattr(result, "error", None)
                detail = getattr(getattr(error, "error", None), "message", "") if error else ""
                discard(result.type, item.custom_id, detail or result.type)
                continue
            message = result.message
            alias = _alias_of(getattr(message, "model", ""))
            usage_by_alias[alias] = _add_usage(
                usage_by_alias.get(alias), TokenUsage.from_usage(message.usage)
            )
            count_by_alias[alias] = count_by_alias.get(alias, 0) + 1
            lead_id = scoring.lead_id_from(item.custom_id)
            if lead_id is None:
                discard("custom_id", item.custom_id, "custom_id desconocido")
                continue
            try:
                scores.append(scoring.parse_score(lead_id, self.text_of(message)))
            except scoring.InvalidScore as exc:
                discard("invalido", item.custom_id, str(exc))

        if _batch_already_tracked(batch_id):
            logger.info("Batch %s: costo ya registrado, no se vuelve a registrar", batch_id)
        else:
            for alias, tokens in usage_by_alias.items():
                self.track_usage(
                    alias,
                    scoring.SCORE_CONCEPTO,
                    tokens,
                    batch=True,
                    batch_id=batch_id,
                    respuestas=count_by_alias[alias],
                    prompt_version=prompt.version,
                )
        logger.info(
            "Batch %s: %d scores válidos, %d descartados %s",
            batch_id, len(scores), sum(discarded.values()), discarded or "",
        )
        return scores

    def generate_content(
        self, kind: ServiceKind, lead_context: dict[str, Any], schema: dict[str, Any]
    ) -> GeneratedContent:
        raise NotImplementedError("generate_content: tarea 3.I1")
