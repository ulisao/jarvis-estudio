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

Contenido (3.I1): `generate_content` pide el `content.json` de una plantilla a
Sonnet (Haiku si no hay presupuesto → `economico=True`), llamada normal con el
system (prompt + schema) cacheado; ver `apps.llm.content`.

Landing a medida (8.I1): `generate_landing_html` le pide a Sonnet con visión el
`index.html` completo (streaming, solo Sonnet); ver `apps.llm.landing`.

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
    BrandProfile,
    GeneratedContent,
    GeneratedHtml,
    GuionPieza,
    IdeasPropuestas,
    Lead,
    LeadScore,
    ServiceKind,
    WorkPlan,
    comandos_a_revisar,
)

from . import brand, content, landing, marketing, scoring, workplan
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

    def generate_content(
        self,
        kind: ServiceKind,
        lead_context: dict[str, Any],
        schema: dict[str, Any],
        *,
        previous_error: str | None = None,
    ) -> GeneratedContent:
        """`content.json` para la plantilla `kind` (Sonnet; Haiku si no hay
        presupuesto, con `economico=True`). Ver `apps.llm.content`.

        No valida contra `schema` ni reintenta: devuelve lo que vino, con el
        postproceso anti-invención y los requeridos faltantes en `"[COMPLETAR]"`
        (si no vino un objeto JSON, `content == {}`). El reintento lo hace 3.F4
        pasando el error de validación en `previous_error` (keyword opcional, no
        está en el contrato).

        `ValueError` con `ninguno`; `BudgetExceeded` sin presupuesto ni para Haiku."""
        prompt = content.load_content_prompt(kind)  # antes de gastar nada
        kind = ServiceKind(kind)
        sdk = self.sdk
        system = content.system_text(prompt, schema)
        user = content.user_message(lead_context, previous_error)
        max_tokens = content.CONTENT_MAX_TOKENS
        alias = self.choose_model(
            "sonnet",
            lambda a: estimate_cost_usd(a, user, max_tokens=max_tokens, system=system),
        )
        message = sdk.messages.create(
            **self.message_params(alias, user, max_tokens=max_tokens, system=system)
        )
        extra: dict[str, Any] = {"kind": kind.value, "prompt_version": prompt.version}
        if alias != "sonnet":
            extra["solicitado"] = "sonnet"
        if previous_error:
            extra["reintento"] = True
        self.track_usage(alias, content.concepto_for(kind), message.usage, **extra)
        if getattr(message, "stop_reason", None) == "max_tokens":
            logger.warning("generate_content(%s): respuesta cortada por max_tokens", kind.value)
        data = content.postprocess(content.parse_content(self.text_of(message)), lead_context, schema)
        return GeneratedContent(content=data, model=alias, economico=alias != "sonnet")

    def generate_landing_html(
        self,
        lead_context: dict[str, Any],
        fotos: list[tuple[str, bytes]],
        referencias: list[bytes],
        *,
        previous_error: str | None = None,
    ) -> GeneratedHtml:
        """Landing completa a medida: Sonnet con visión escribe el `index.html` (8.I1).

        `fotos`: `(src, bytes)`; el HTML tiene que usar cada `src` tal cual. `referencias`:
        capturas de estilo (inspiración, no se copian). Solo Sonnet, con streaming: sin
        presupuesto lanza `BudgetExceeded` (no cae a Haiku). Si la API falla sube la
        excepción del SDK y no se registra costo. No valida el HTML (lo hace el
        llamador); si la respuesta se cortó por `max_tokens` el HTML llega sin
        `</html>`. `previous_error` (keyword opcional) es el error de validación del
        intento anterior. Ver `apps.llm.landing`."""
        sdk = self.sdk
        prompt = landing.load_landing_prompt()  # antes de gastar nada
        blocks, n_images = landing.build_content(lead_context, fotos, referencias, previous_error)
        estimate = landing.estimate_cost("sonnet", blocks, prompt.text, n_images)
        if not costs.allow(budget_key("sonnet"), estimate):
            raise BudgetExceeded(f"sin presupuesto para Sonnet (estimado USD {estimate})")
        params = {
            "model": model_id("sonnet"),
            "max_tokens": landing.LANDING_MAX_TOKENS,
            "system": [{"type": "text", "text": prompt.text, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": blocks}],
        }
        extra: dict[str, Any] = {
            "imagenes": n_images,
            "fotos": len(fotos or []),
            "prompt_version": prompt.version,
        }
        # Un error al abrir el stream (400, 429, 529) no se cobra; uno a mitad del stream sí (lo
        # generado se paga): ahí se registra el estimado, porque el uso real no llega.
        with sdk.messages.stream(**params) as stream:
            try:
                message = stream.get_final_message()
            except Exception:
                costs.track(
                    budget_key("sonnet"), landing.LANDING_CONCEPTO, estimate,
                    estimado=True, modelo="sonnet", model_id=model_id("sonnet"), **extra,
                )
                raise
        if previous_error:
            extra["reintento"] = True
        usd = self.track_usage("sonnet", landing.LANDING_CONCEPTO, message.usage, **extra)
        if getattr(message, "stop_reason", None) == "max_tokens":
            logger.warning("generate_landing_html: respuesta cortada por max_tokens")
        return GeneratedHtml(html=landing.extract_html(self.text_of(message)), model="sonnet", usd=float(usd))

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

    def analyze_brand(self, lead_context: dict[str, Any], imagenes: list[bytes]) -> BrandProfile:
        """`BrandProfile` del comercio desde sus fotos (hasta 9) y los datos de
        `lead_context` (bio, captions). Solo Haiku con visión; sin imágenes válidas
        trabaja con el texto y deja `estilo_fotos` vacío. Si la respuesta no es JSON
        reintenta una vez con un mensaje de corrección (`InvalidBrandProfile` si
        sigue mal). `BudgetExceeded` sin presupuesto (también antes del reintento).
        Ver `apps.llm.brand`."""
        sdk = self.sdk
        prompt = brand.load_brand_prompt()
        blocks = brand.image_blocks(imagenes)
        text = brand.user_text(lead_context, len(blocks))
        system = [{"type": "text", "text": prompt.text, "cache_control": {"type": "ephemeral"}}]
        messages: list[dict[str, Any]] = [
            {"role": "user", "content": [*blocks, {"type": "text", "text": text}]}
        ]
        for attempt in (1, 2):
            alias = self.choose_model(
                "haiku", lambda a: brand.estimate_cost(a, text, prompt.text, len(blocks))
            )
            message = sdk.messages.create(
                model=model_id(alias),
                max_tokens=brand.BRAND_MAX_TOKENS,
                system=system,
                messages=messages,
            )
            extra: dict[str, Any] = {"imagenes": len(blocks), "prompt_version": prompt.version}
            if attempt == 2:
                extra["reintento"] = True
            self.track_usage(alias, brand.BRAND_CONCEPTO, message.usage, **extra)
            answer = self.text_of(message)
            try:
                perfil = brand.parse_profile(answer, n_images=len(blocks))
            except brand.InvalidBrandProfile as exc:
                logger.warning("analyze_brand: respuesta sin JSON válido (intento %d): %s", attempt, exc)
                if attempt == 2:
                    raise
                messages = [
                    *messages,
                    {"role": "assistant", "content": answer or "(vacío)"},
                    {"role": "user", "content": brand.CORRECTION},
                ]
                continue
            if not blocks:
                perfil.estilo_fotos = ""
            # los índices del modelo son de las fotos enviadas: pasarlos a la lista original
            originales = brand.valid_image_indices(imagenes)
            perfil.fotos_utiles = [originales[i] for i in perfil.fotos_utiles]
            return perfil
        raise AssertionError("inalcanzable")  # pragma: no cover
