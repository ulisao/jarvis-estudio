"""Dossier de los mejores leads de la semana (13.D2).

Desde 2026-12-07 Jarvis **no arma demos**: la IA no diseña bien en un solo intento, así que
Ulises las diseña a mano con Claude, iterando, a partir del brief de la ficha del lead
(`apps.leads.brief`). Acá queda solo la investigación.

Flujo (`correr_semana`, lunes 06:00, después de que el puntaje del domingo se recolectó):

1. Candidatos: hasta `DEMOS_POR_SEMANA` leads en `sugerido`/`contactar` con puntaje
   >= `DEMOS_SCORE_MIN` y sin dossier, del mejor puntaje al peor.
2. Dossier (Haiku + búsqueda web): qué vende, cómo vende hoy, dolores con fuente, qué necesita
   (`landing` | `bot_whatsapp` | `ecommerce` | `ninguno`), objeciones, frase de apertura y datos
   reales para la demo.
3. Aviso en el panel con el link a la ficha, donde está el brief para copiar. Jarvis nunca
   contacta al comercio.

Presupuesto: además del techo general de `core.costs`, lo que gastan los dossiers en el mes
(`CONCEPTOS`) no pasa `DEMOS_TOPE_MENSUAL_USD`: antes de cada lead se reserva
`RESERVA_POR_LEAD_USD`. (Los nombres `DEMOS_*` quedan por compatibilidad con el `.env`.)
"""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db.models import Sum
from django.utils import timezone

from core import costs
from core.contracts import types as ct

from .models import Interaction, Lead

logger = logging.getLogger(__name__)

RESERVA_POR_LEAD_USD = Decimal("0.15")  # peor caso: dossier de Haiku con 4 búsquedas
ESTADOS_CANDIDATOS = (ct.LeadStatus.SUGERIDO.value, ct.LeadStatus.CONTACTAR.value)
NECESIDAD_LABELS = {
    "landing": "Landing",
    "bot_whatsapp": "Bot de WhatsApp",
    "ecommerce": "Tienda online (e-commerce)",
    "ninguno": "Nada por ahora",
}
# Los conceptos de demo quedan para contar lo que se gastó antes de sacarlas en el mes.
CONCEPTOS = ("dossier_lead", "dossier_busquedas", "demo_landing", "demo_bot")


# --- Configuración y presupuesto ---------------------------------------------------


def activo() -> bool:
    return bool(getattr(settings, "DEMOS_ACTIVO", True))


def por_semana() -> int:
    return max(int(getattr(settings, "DEMOS_POR_SEMANA", 3)), 0)


def tope_mes() -> Decimal:
    return costs.to_usd(getattr(settings, "DEMOS_TOPE_MENSUAL_USD", 2))


def gastado_mes(now=None) -> Decimal:
    from core.costs.models import ApiCost

    start, end = costs.month_bounds(now)
    total = ApiCost.objects.filter(
        proveedor="anthropic", concepto__in=CONCEPTOS, fecha__gte=start, fecha__lt=end
    ).aggregate(s=Sum("usd"))["s"]
    return costs.to_usd(total or 0)


def hay_presupuesto() -> bool:
    return gastado_mes() + RESERVA_POR_LEAD_USD <= tope_mes()


# --- Datos del lead ---------------------------------------------------------------


def candidatos(n: int | None = None) -> list[Lead]:
    n = por_semana() if n is None else n
    minimo = int(getattr(settings, "DEMOS_SCORE_MIN", 70))
    qs = Lead.objects.filter(status__in=ESTADOS_CANDIDATOS, score__gte=minimo, dossier={})
    return list(qs.order_by("-score", "id")[: max(n, 0)])


def _web_check_resumen(check: dict[str, Any]) -> dict[str, Any]:
    claves = ("exists", "final_url", "status", "https", "viewport", "whatsapp_link", "footer_year",
              "social_profile", "anuncios", "error")
    return {k: check[k] for k in claves if k in check}


def lead_payload(lead: Lead) -> dict[str, Any]:
    perfil = lead.instagram_perfil or {}
    ig: dict[str, Any] = {}
    if lead.instagram and lead.instagram_estado == Lead.IGEstado.CONFIRMADO:
        ig = {
            "usuario": lead.instagram,
            "bio": perfil.get("bio", ""),
            "categoria": perfil.get("categoria", ""),
            "seguidores": perfil.get("seguidores"),
        }
    return {
        "nombre": lead.nombre,
        "rubro": lead.rubro,
        "localidad": lead.localidad,
        "direccion": lead.direccion,
        "web": lead.web,
        "rating": lead.rating,
        "cantidad_resenas": lead.user_rating_count,
        "web_check": _web_check_resumen(lead.web_check or {}),
        "instagram": ig,
        "perfil_de_marca": lead.brand_profile or {},
        "motivo_del_puntaje": lead.motivo,
    }


# --- Dossier ----------------------------------------------------------------------


def procesar(lead: Lead, llm=None, *, forzar: bool = False) -> Lead:
    """Arma el dossier (si no tiene, o siempre con `forzar`). Un dossier inválido queda como
    `{"error": ...}`; si se estaba rehaciendo uno bueno, ese se conserva con `abordaje_error`.
    `BudgetExceeded` sube."""
    from apps.llm import dossier as dz

    if lead.dossier and not forzar:
        return lead
    if llm is None:
        from core.contracts.registry import get_llm_client

        llm = get_llm_client()
    previo = lead.dossier if (lead.dossier and not lead.dossier.get("error")) else {}
    busquedas = int(getattr(settings, "DOSSIER_BUSQUEDAS_MAX", 4))
    try:
        lead.dossier = {**llm.investigar_lead(lead_payload(lead), max_busquedas=busquedas),
                        "creado": timezone.now().isoformat()}
    except dz.DossierInvalido as exc:
        logger.warning("dossier: inválido para el lead %s: %s", lead.pk, exc)
        if previo:
            lead.dossier = {**previo, "abordaje_error": str(exc)[:300]}
        else:
            lead.dossier = {"error": str(exc)[:300], "creado": timezone.now().isoformat()}
        lead.save(update_fields=["dossier", "updated_at"])
        return lead
    lead.save(update_fields=["dossier", "updated_at"])
    gancho = (lead.dossier.get("abordaje") or {}).get("gancho")
    texto = f"Dossier: {lead.dossier.get('resumen', '')}" + (f"\nGancho: {gancho}" if gancho else "")
    Interaction.objects.create(
        lead=lead, kind=ct.InteractionKind.NOTA.value, text=texto[:2000],
        extra={"origen": "dossier"},
    )
    return lead


# --- Plan de visita a pedido (2026-12-11) -------------------------------------------


def tiene_abordaje(lead: Lead) -> bool:
    d = lead.dossier or {}
    return bool(not d.get("error") and (d.get("abordaje") or {}).get("guion"))


def _clave_en_curso(pk: int) -> str:
    return f"preparar_visita:{pk}"


def preparando(lead: Lead) -> bool:
    from django.core.cache import cache

    return bool(cache.get(_clave_en_curso(lead.pk)))


def pedir_plan(lead: Lead) -> str:
    """Botón "Preparar la visita" de la ficha: encola la investigación de ese lead (sirve para
    cualquier lead, no solo los de la corrida semanal). Devuelve `encolado`, `en_curso`,
    `sin_presupuesto` o `apagado`."""
    from django.core.cache import cache

    if not activo():
        return "apagado"
    if not hay_presupuesto():
        return "sin_presupuesto"
    if not cache.add(_clave_en_curso(lead.pk), 1, timeout=15 * 60):
        return "en_curso"
    from .tasks import preparar_visita

    try:
        preparar_visita.delay(lead.pk)
    except Exception:
        cache.delete(_clave_en_curso(lead.pk))
        raise
    return "encolado"


def preparar(lead_id: int, *, llm=None) -> dict[str, Any]:
    """Lo que corre el worker: rehace el dossier con el plan de abordaje."""
    from django.core.cache import cache

    from core.contracts.ports import BudgetExceeded

    try:
        lead = Lead.objects.filter(pk=lead_id).first()
        if lead is None:
            return {"estado": "no_existe"}
        if not hay_presupuesto():
            return {"estado": "sin_presupuesto"}
        try:
            procesar(lead, llm, forzar=True)
        except BudgetExceeded as exc:
            logger.warning("preparar_visita: sin presupuesto: %s", exc)
            return {"estado": "sin_presupuesto"}
        return {"estado": "ok" if tiene_abordaje(lead) else "sin_plan"}
    finally:
        cache.delete(_clave_en_curso(lead_id))


# --- Aviso por Telegram ------------------------------------------------------------


def aviso(lead: Lead) -> str:
    """Texto plano (sin Markdown) del aviso de un lead investigado."""
    d = lead.dossier or {}
    lineas = [f"🔍 {lead.nombre} · {lead.localidad} · puntaje {lead.score} · #{lead.pk}"]
    if d.get("error"):
        lineas.append(f"No se pudo armar el dossier: {d['error']}")
        return "\n".join(lineas)
    lineas += [d.get("resumen", ""), "", f"Necesita: {NECESIDAD_LABELS.get(d.get('necesidad'), d.get('necesidad'))}"]
    if d.get("por_que"):
        lineas.append(d["por_que"])
    for dolor in (d.get("dolores") or [])[:3]:
        fuente = f" ({dolor['fuente']})" if dolor.get("fuente") else ""
        lineas.append(f"• {dolor['texto']}{fuente}")
    plan = d.get("abordaje") or {}
    if plan.get("gancho"):
        lineas += ["", f"Para arrancar: {plan['gancho']}"]
    elif d.get("apertura"):
        lineas += ["", f"Para arrancar: {d['apertura']}"]
    if plan.get("cuando_ir"):
        lineas.append(f"Cuándo ir: {plan['cuando_ir']}")
    lineas += ["", "El plan para la visita (guion, preguntas y objeciones) está en su ficha (Ventas → Leads)."]
    return "\n".join(lineas)


def avisar(lead: Lead, notifier=None) -> None:
    if notifier is None:
        from core.contracts.registry import get_notifier

        notifier = get_notifier()
    try:
        notifier.send(aviso(lead))
    except Exception:
        logger.exception("dossier: no se pudo avisar el lead %s", lead.pk)


# --- Corrida semanal ---------------------------------------------------------------


def correr_semana(*, llm=None, notifier=None) -> dict[str, Any]:
    from core.contracts.ports import BudgetExceeded

    resumen: dict[str, Any] = {"procesados": [], "cortado": None, "errores": 0}
    if not activo():
        resumen["cortado"] = "apagado"
        return resumen
    for lead in candidatos():
        if not hay_presupuesto():
            resumen["cortado"] = "tope_demos"
            break
        try:
            procesar(lead, llm)
        except BudgetExceeded as exc:
            logger.warning("dossier: sin presupuesto: %s", exc)
            resumen["cortado"] = "presupuesto"
            break
        except Exception:
            logger.exception("dossier: falló el lead %s", lead.pk)
            resumen["errores"] += 1
            continue
        resumen["procesados"].append(lead.pk)
        avisar(lead, notifier)
    return resumen
