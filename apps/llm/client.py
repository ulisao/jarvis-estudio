"""`LLMClient` real sobre el SDK oficial de Anthropic, con presupuesto (tarea 1.I1).

Registrar en `JARVIS_PORTS`: ``"llm_client": "apps.llm.client.AnthropicLLMClient"``.

Flujo de cada llamada:

1. Se elige el modelo con `choose_model`: `costs.allow("anthropic:<alias>", estimado)`.
   `sonnet` sin presupuesto cae a `haiku` (se loguea); `haiku` sin presupuesto lanza
   `BudgetExceeded`. El estimado sale de `apps.llm.tokens` (peor caso).
2. Llamada al SDK (con `max_retries=1`). Si la API falla, la excepción del SDK sube y **no**
   se registra costo; si un stream se corta a mitad, se registra el estimado (lo generado se paga).
3. `costs.track(...)` con el costo real calculado desde `message.usage`.

Prompt caching: `system` va como bloque de texto con ``cache_control: ephemeral``.
Si el system es más corto que el mínimo cacheable del modelo, la API no cachea y
no da error (se cobra como input normal).

Puntuación (1.I2): `score_leads_batch` manda un request de Batch API por lead
(Haiku, system = `prompts/score_lead.md`, usuario = JSON del lead; ver
`apps.llm.scoring`) y `collect_batch` valida las respuestas y registra el costo
con precio de Batch.

Plan de trabajo (9.I1, 9.I2): `generate_work_plan` (16000 tokens, sin streaming; si se corta por
`max_tokens` marca `truncado` y agrega un aviso al final) arma el plan en Markdown de una consulta de
la web con Sonnet (sin caer a Haiku); ver `apps.llm.workplan`.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from decimal import Decimal
from typing import Any

from core import costs
from core.contracts.ports import BatchNotReady, BudgetExceeded, LLMUnavailable
from core.contracts.types import (
    GuionPieza,
    IdeasPropuestas,
    Lead,
    LeadScore,
    WorkPlan,
    comandos_a_revisar,
)

from . import dossier, marketing, scoring, workplan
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


def _pasajero(exc: Exception) -> bool:
    """Error del SDK por el que conviene reintentar: conexión/timeout, rate limit o un 5xx."""
    import anthropic

    return isinstance(exc, (anthropic.APIConnectionError, anthropic.RateLimitError, anthropic.InternalServerError))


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

            # User keys (sk-ant-usr-...) are not workspace-scoped: the API requires this header.
            workspace = getattr(settings, "ANTHROPIC_WORKSPACE_ID", "")
            headers = {"anthropic-workspace-id": workspace} if workspace else None
            import httpx

            # max_retries=1 (el default es 2): un reintento de un request que ya llegó se puede cobrar.
            # 120 s por request (10 para conectar): el plan de trabajo pide el suyo, más largo.
            self._client = anthropic.Anthropic(
                api_key=api_key,
                default_headers=headers,
                max_retries=1,
                timeout=httpx.Timeout(120.0, connect=10.0),
            )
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

    def generate_work_plan(self, consulta: dict[str, Any]) -> WorkPlan:
        """Plan de trabajo en Markdown para una consulta de la web (9.I1).

        Solo Sonnet: sin presupuesto lanza `BudgetExceeded` (no cae a Haiku). El texto
        del cliente va como JSON dentro de `<consulta>` (dato, no instrucciones) y no
        puede cerrar el bloque. Si la API falla sube la excepción del SDK y no se
        registra costo. Si los bloques de código traen comandos o links, `revisar=True` y
        un aviso debajo del título. Ver `apps.llm.workplan`."""
        sdk = self.sdk
        prompt = workplan.load_work_plan_prompt()  # antes de gastar nada
        user = workplan.user_message(consulta)
        estimate = workplan.estimate_cost("sonnet", user, prompt.text)
        if not costs.allow(budget_key("sonnet"), estimate):
            raise BudgetExceeded(f"sin presupuesto para Sonnet (estimado USD {estimate})")
        try:
            message = sdk.messages.create(
                **self.message_params(
                    "sonnet", user, max_tokens=workplan.WORK_PLAN_MAX_TOKENS, system=prompt.text
                ),
                timeout=workplan.WORK_PLAN_TIMEOUT_S,
            )
        except Exception as exc:
            # Red, timeout, 429 o 5xx (529 = sobrecarga): pasajero, quien llama reintenta más tarde.
            if _pasajero(exc):
                raise LLMUnavailable(f"Anthropic no respondió ({type(exc).__name__})") from exc
            raise
        necesidad = workplan.clean_consulta(consulta)["necesidad"].lower()
        usd = self.track_usage(
            "sonnet",
            workplan.WORK_PLAN_CONCEPTO,
            message.usage,
            prompt_version=prompt.version,
            necesidad=necesidad,
        )
        markdown = workplan.clean_markdown(self.text_of(message))
        hallazgos = comandos_a_revisar(markdown, workplan.clean_consulta(consulta)["instagram"])
        if hallazgos:
            logger.warning("generate_work_plan: el plan trae comandos o links para revisar: %s", hallazgos)
            markdown = workplan.with_review_notice(markdown, hallazgos)
        truncado = getattr(message, "stop_reason", None) == "max_tokens"
        if truncado:
            logger.warning("generate_work_plan: respuesta cortada por max_tokens")
            markdown = workplan.with_truncation_notice(markdown)
        return WorkPlan(
            markdown=markdown,
            titulo=workplan.titulo_for(consulta),
            model="sonnet",
            usd=float(usd),
            truncado=truncado,
            revisar=bool(hallazgos),
        )

    def _tool_call(
        self,
        alias: ModelAlias,
        system: str,
        user: str,
        tool: dict[str, Any],
        *,
        max_tokens: int,
        estimate: Decimal,
        concepto: str,
        **extra: Any,
    ) -> tuple[dict[str, Any] | None, Decimal]:
        """Una llamada con tool use forzado: `(input de la tool o None, usd)`. Antes pide
        presupuesto (`BudgetExceeded`, sin tocar el SDK) y después registra el costo real."""
        sdk = self.sdk
        if not costs.allow(budget_key(alias), estimate):
            raise BudgetExceeded(f"sin presupuesto para {alias.capitalize()} (estimado USD {estimate})")
        try:
            message = sdk.messages.create(
                **self.message_params(alias, user, max_tokens=max_tokens, system=system),
                tools=[tool],
                tool_choice={"type": "tool", "name": tool["name"]},
            )
        except Exception as exc:
            if _pasajero(exc):
                raise LLMUnavailable(f"Anthropic no respondió ({type(exc).__name__})") from exc
            raise
        usd = self.track_usage(alias, concepto, message.usage, **extra)
        for block in getattr(message, "content", None) or []:
            if getattr(block, "type", None) == "tool_use" and getattr(block, "name", None) == tool["name"]:
                data = getattr(block, "input", None)
                return (data if isinstance(data, dict) else None), usd
        return None, usd

    def extraer(
        self,
        system: str,
        user: str,
        tool: dict[str, Any],
        *,
        model: ModelAlias = "haiku",
        max_tokens: int = 1024,
        concepto: str = "extraer",
        imagenes: list[tuple[str, bytes]] | None = None,
    ) -> tuple[dict[str, Any] | None, float]:
        """Ver `LLMClient.extraer`. Cada imagen se estima como ~1600 tokens de entrada."""
        import base64
        import json as _json

        sdk = self.sdk
        imagenes = list(imagenes or [])
        relleno = "x" * (6400 * len(imagenes))  # ~1600 tokens por imagen, para el estimado

        def estimar(alias: str) -> Decimal:
            return estimate_cost_usd(alias, user + _json.dumps(tool) + relleno, max_tokens=max_tokens, system=system)

        alias = self.choose_model(model, estimar)
        params = self.message_params(alias, user, max_tokens=max_tokens, system=system)
        if imagenes:
            bloques: list[dict[str, Any]] = [
                {"type": "image", "source": {"type": "base64", "media_type": mt, "data": base64.b64encode(b).decode()}}
                for mt, b in imagenes
            ]
            params["messages"][0]["content"] = [*bloques, {"type": "text", "text": user}]
        try:
            message = sdk.messages.create(**params, tools=[tool], tool_choice={"type": "tool", "name": tool["name"]})
        except Exception as exc:
            if _pasajero(exc):
                raise LLMUnavailable(f"Anthropic no respondió ({type(exc).__name__})") from exc
            raise
        extra = {"solicitado": model} if alias != model else {}
        usd = self.track_usage(alias, concepto, message.usage, imagenes=len(imagenes), **extra)
        for block in getattr(message, "content", None) or []:
            if getattr(block, "type", None) == "tool_use" and getattr(block, "name", None) == tool["name"]:
                data = getattr(block, "input", None)
                return (data if isinstance(data, dict) else None), float(usd)
        return None, float(usd)

    def generate_guion(
        self,
        pieza: dict[str, Any],
        contexto: dict[str, Any],
        *,
        feedback: str | None = None,
        previous_error: str | None = None,
    ) -> GuionPieza:
        """Guion JSON de un reel, carrusel o historia (12.I1). Solo Sonnet: sin presupuesto lanza
        `BudgetExceeded` (no cae a Haiku). La pieza va como dato en `<pieza>`; la salida llega por
        tool use con `guion.schema.json` de `input_schema` y se valida con `validar_guion`. Inválido:
        un reintento con los errores; si vuelve a fallar, `marketing.InvalidGuion`. Ver `apps.llm.marketing`."""
        from core.contracts.guion import validar_guion

        self.sdk  # sin clave falla antes de tocar el presupuesto
        prompt = marketing.load_guion_prompt()
        tool = marketing.guion_tool()
        total = Decimal("0")
        error = previous_error
        for attempt in (1, 2):
            user = marketing.guion_user_message(pieza, contexto, feedback=feedback, previous_error=error)
            extra: dict[str, Any] = {"prompt_version": prompt.version, "formato": str((pieza or {}).get("formato", ""))}
            if error:
                extra["reintento"] = True
            data, usd = self._tool_call(
                "sonnet", prompt.text, user, tool,
                max_tokens=marketing.GUION_MAX_TOKENS,
                estimate=marketing.guion_estimate(user, prompt.text, tool),
                concepto=marketing.GUION_CONCEPTO,
                **extra,
            )
            total += usd
            data = marketing.completar_duraciones(marketing.desenvolver_guion(data))
            errores = ["no devolvió el guion por la herramienta"] if data is None else validar_guion(data)
            if not errores:
                return GuionPieza(data=data, model="sonnet", usd=float(total))
            error = "\n".join(f"- {e}" for e in errores[: marketing.ERRORES_MAX])
            logger.warning("generate_guion: guion inválido (intento %d): %s", attempt, error)
        raise marketing.InvalidGuion(f"el guion no pasó la validación dos veces:\n{error}")

    def proponer_ideas(self, contexto: dict[str, Any], *, cantidad: int = 5) -> IdeasPropuestas:
        """Ideas de piezas para el banco (agente de marketing). Solo Haiku (`BudgetExceeded` sin
        presupuesto). Tool use `{ideas: [...]}`; cada idea se valida con `validar_idea` y se descartan
        las de tema repetido (contra `piezas_existentes` y `temas_recientes`). Sin ninguna válida:
        un reintento con los motivos; si sigue igual, `marketing.InvalidIdeas`."""
        self.sdk
        cantidad = max(int(cantidad), 1)
        prompt = marketing.load_ideas_prompt()
        tool = marketing.ideas_tool(cantidad)
        total = Decimal("0")
        error: str | None = None
        for attempt in (1, 2):
            user = marketing.ideas_user_message(contexto, cantidad, previous_error=error)
            extra: dict[str, Any] = {"prompt_version": prompt.version, "cantidad": cantidad}
            if error:
                extra["reintento"] = True
            data, usd = self._tool_call(
                "haiku", prompt.text, user, tool,
                max_tokens=marketing.IDEAS_MAX_TOKENS,
                estimate=marketing.ideas_estimate(user, prompt.text, tool),
                concepto=marketing.IDEAS_CONCEPTO,
                **extra,
            )
            total += usd
            ideas, motivos = marketing.filtrar_ideas((data or {}).get("ideas"), contexto, cantidad)
            if ideas:
                return IdeasPropuestas(ideas=ideas, model="haiku", usd=float(total))
            error = "\n".join(f"- {m}" for m in motivos) or "no devolvió ideas por la herramienta"
            logger.warning("proponer_ideas: sin ideas válidas (intento %d): %s", attempt, error)
        raise marketing.InvalidIdeas(f"ninguna idea válida dos veces:\n{error}")

    # --- Dossier de los mejores leads (13.I1) ----------------------------

    def _create(self, **params: Any) -> Any:
        try:
            return self.sdk.messages.create(**params)
        except Exception as exc:
            if _pasajero(exc):
                raise LLMUnavailable(f"Anthropic no respondió ({type(exc).__name__})") from exc
            raise

    def investigar_lead(self, lead: dict[str, Any], *, max_busquedas: int = 4) -> dict[str, Any]:
        """Dossier de un lead con Haiku + `web_search` (ver `apps.llm.dossier`).

        Devuelve el dossier validado más `fuentes` (URLs de los resultados), `busquedas` y `usd`.
        Sin presupuesto: `BudgetExceeded`. Respuesta sin dossier válido: `dossier.DossierInvalido`
        (el costo ya quedó registrado)."""
        self.sdk
        prompt = dossier.load(dossier.DOSSIER_PROMPT)
        user = dossier.dossier_user_message(lead)
        estimate = dossier.dossier_estimate(user, prompt.text, max_busquedas)
        if not costs.allow(budget_key("haiku"), estimate):
            raise BudgetExceeded(f"sin presupuesto para el dossier (estimado USD {estimate})")
        params = self.message_params("haiku", user, max_tokens=dossier.DOSSIER_MAX_TOKENS, system=prompt.text)
        params["tools"] = [dossier.web_search_tool(max_busquedas)]
        messages = list(params["messages"])
        usage: TokenUsage | None = None
        busquedas = 0
        content: list[Any] = []
        for _ in range(dossier.MAX_CONTINUACIONES + 1):
            message = self._create(**{**params, "messages": messages})
            usage = _add_usage(usage, TokenUsage.from_usage(message.usage))
            busquedas += dossier.busquedas_de(message.usage)
            content.extend(getattr(message, "content", None) or [])
            if getattr(message, "stop_reason", None) != "pause_turn":
                break
            messages = [*messages, {"role": "assistant", "content": message.content}]
        usd = self.track_usage("haiku", dossier.DOSSIER_CONCEPTO, usage, prompt_version=prompt.version)
        if busquedas:
            busq_usd = dossier.USD_POR_BUSQUEDA * busquedas
            costs.track(budget_key("haiku"), "dossier_busquedas", busq_usd, busquedas=busquedas)
            usd += busq_usd
        texto = "".join(getattr(b, "text", "") for b in content if getattr(b, "type", None) == "text")
        data = dossier.parse_dossier(texto)
        return {**data, "fuentes": dossier.fuentes_de(content), "busquedas": busquedas, "usd": float(usd)}
