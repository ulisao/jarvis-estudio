"""Consejo de ventas después de cada visita (2026-12-11).

Ulises no viene de ventas: cuando marca cómo le fue en un comercio (y, si quiere, escribe en dos
líneas qué pasó), Jarvis le devuelve un consejo corto y concreto para la próxima visita. Lo arma
Haiku en el worker (unos USD 0,003) y queda en el historial del lead como nota "Consejo: ...";
la ficha muestra el último y la ruta del día los más recientes.

Nada sale hacia el comercio.
"""

from __future__ import annotations

import logging
from typing import Any

from django.conf import settings
from django.db import transaction

from core.contracts import types as ct

from .models import Interaction, Lead

logger = logging.getLogger(__name__)

PROMPT = "consejo_visita"
CONCEPTO = "consejo_visita"
MAX_TOKENS = 400
PREFIJO = "Consejo: "


def activo() -> bool:
    return bool(getattr(settings, "CONSEJOS_ACTIVO", True))


def corresponde(resultado: str, que_paso: str) -> bool:
    """Hay algo de qué aprender: una visita real, o "no estaba" con algo escrito."""
    return resultado != "no_estaba" or bool((que_paso or "").strip())


def pedir(lead: Lead) -> None:
    """Encola el consejo cuando termina la transacción del resultado."""
    if not activo():
        return
    from .tasks import consejo_visita

    def _encolar() -> None:
        try:
            consejo_visita.delay(lead.pk)
        except Exception:
            logger.exception("consejo: no se pudo encolar el lead %s", lead.pk)

    transaction.on_commit(_encolar)


def _consejos(qs) -> list[Interaction]:
    return list(qs.filter(extra__origen="consejo").order_by("-created_at", "-id"))


def ultimo(lead: Lead) -> str:
    c = _consejos(lead.interactions.all())[:1]
    return c[0].text.removeprefix(PREFIJO) if c else ""


def recientes(n: int = 3) -> list[Interaction]:
    return _consejos(Interaction.objects.select_related("lead"))[:n]


def payload(lead: Lead) -> dict[str, Any]:
    from .resultados import RESULTADOS, aprendizaje

    d = {} if (lead.dossier or {}).get("error") else (lead.dossier or {})
    plan = d.get("abordaje") or {}
    visita = lead.interactions.filter(extra__origen="panel", extra__resultado__isnull=False).order_by("-created_at", "-id").first()
    apr = aprendizaje()
    return {
        "comercio": {"nombre": lead.nombre, "rubro": lead.rubro, "localidad": lead.localidad},
        "plan_que_tenia": {k: plan.get(k) for k in ("gancho", "guion", "cuando_ir", "paso_siguiente") if plan.get(k)}
        or ({"apertura": d["apertura"]} if d.get("apertura") else {}),
        "resultado": RESULTADOS.get(lead.resultado, {}).get("label", lead.resultado),
        "motivo": lead.resultado_motivo,
        "que_paso": ((visita.extra or {}).get("que_paso") if visita else "") or "",
        "sus_numeros": {"visitas": apr["visitas"], "le_interesó": apr["interes"], "cerró": apr["cerrados"],
                        "motivos_del_no": [m for m, _ in apr["motivos_no"]]},
        "consejos_anteriores": [c.text.removeprefix(PREFIJO) for c in recientes(3)],
    }


def generar(lead_id: int, *, llm=None) -> str:
    """Lo que corre el worker. Devuelve el consejo ("" si no se pudo)."""
    from apps.llm.dossier import _tagged
    from apps.llm.scoring import load_prompt
    from core.contracts.ports import BudgetExceeded

    lead = Lead.objects.filter(pk=lead_id).first()
    if lead is None or not lead.resultado:
        return ""
    if llm is None:
        from core.contracts.registry import get_llm_client

        llm = get_llm_client()
    import inspect

    prompt = load_prompt(PROMPT)
    kwargs: dict[str, Any] = {"model": "haiku", "max_tokens": MAX_TOKENS, "system": prompt.text}
    if "concepto" in inspect.signature(llm.complete).parameters:  # el fake del registro no lo tiene
        kwargs["concepto"] = CONCEPTO
    try:
        texto = llm.complete(_tagged("visita", payload(lead)), **kwargs)
    except BudgetExceeded as exc:
        logger.warning("consejo: sin presupuesto: %s", exc)
        return ""
    texto = (texto or "").strip()[:1200]
    if not texto:
        return ""
    Interaction.objects.create(
        lead=lead, kind=ct.InteractionKind.NOTA.value, text=PREFIJO + texto,
        extra={"origen": "consejo", "resultado": lead.resultado, "prompt_version": prompt.version},
    )
    return texto
