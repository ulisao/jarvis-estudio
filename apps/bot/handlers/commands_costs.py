"""/gasto (1.T3): gasto del mes por proveedor contra el presupuesto y el corte."""

from __future__ import annotations

import logging
from datetime import datetime
from decimal import Decimal

from django.conf import settings
from django.utils import timezone

from apps.bot.brief import format_usd, local_tz
from apps.bot.router import Context, router
from core import costs

log = logging.getLogger(__name__)

PROVIDER_LABELS = {
    "anthropic": "🤖 Anthropic (IA)",
    "google_places": "📍 Google Places",
    "vapi": "📞 Vapi (voz)",
}
MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
          "septiembre", "octubre", "noviembre", "diciembre")


def _usd(value) -> Decimal:
    return Decimal(str(value))


def anthropic_by_model(now: datetime | None = None) -> dict[str, Decimal]:
    """Gasto de Anthropic del mes separado por `metadata["modelo"]` (haiku/sonnet/otro)."""
    from core.costs.models import ApiCost

    start, end = costs.month_bounds(now)
    out: dict[str, Decimal] = {}
    rows = ApiCost.objects.filter(proveedor="anthropic", fecha__gte=start, fecha__lt=end)
    for modelo, usd in rows.values_list("metadata__modelo", "usd"):
        key = modelo if modelo in ("haiku", "sonnet") else "otro"
        out[key] = out.get(key, Decimal("0")) + usd
    return out


def places_requests_used(now: datetime | None = None) -> int:
    """Requests de Places del mes: filas `ApiCost` de `google_places` (criterio de 1.D2)."""
    from core.costs.models import ApiCost

    start, end = costs.month_bounds(now)
    return ApiCost.objects.filter(proveedor="google_places", fecha__gte=start, fecha__lt=end).count()


def places_requests_left(now: datetime | None = None) -> int | None:
    """Requests de Places que quedan este mes según `PLACES_MONTHLY_REQUEST_LIMIT`;
    `None` si no se puede calcular."""
    try:
        limit = int(getattr(settings, "PLACES_MONTHLY_REQUEST_LIMIT", 900))
        return max(limit - places_requests_used(now), 0)
    except Exception:
        log.exception("no se pudo calcular el cupo de Places")
        return None


def budget_status(total: Decimal, budget: Decimal, hard_stop: Decimal) -> str:
    """Qué queda prendido según el total del mes (misma regla que `costs.allow` con 0)."""
    if total >= budget:
        return "⛔ Llegaste al presupuesto: está todo apagado (IA, Places y voz) hasta el mes que viene."
    if total >= hard_stop:
        return (
            f"⚠️ Pasaste el corte de USD {format_usd(hard_stop)}: apagados voz (Vapi), Sonnet y Places. "
            f"Solo sigue Haiku hasta USD {format_usd(budget)}."
        )
    return f"✅ Todo prendido. Quedan USD {format_usd(hard_stop - total)} hasta el corte de USD {format_usd(hard_stop)}."


def render_gasto(now: datetime) -> str:
    by_provider = costs.month_by_provider(now)
    total = costs.month_total_general(now)  # sin Apify: tiene su tope propio
    budget = _usd(settings.MONTHLY_BUDGET_USD)
    hard_stop = _usd(settings.BUDGET_HARD_STOP_USD)
    local = now.astimezone(local_tz())

    lines = [f"💰 *Gasto de {MONTHS[local.month - 1]} {local.year}*", ""]
    for provider, amount in by_provider.items():
        lines.append(f"{PROVIDER_LABELS.get(provider, provider)}: USD {format_usd(amount)}")
        if provider == "anthropic":
            try:
                models = anthropic_by_model(now)
            except Exception:
                log.exception("no se pudo separar Anthropic por modelo")
                models = {}
            for modelo in ("haiku", "sonnet", "otro"):
                if models.get(modelo):
                    lines.append(f"   · {modelo}: USD {format_usd(models[modelo])}")
        if provider == "google_places":
            left = places_requests_left(now)
            if left is not None:
                lines.append(f"   · {places_requests_used(now)} requests, quedan {left} este mes")
        cap = costs.provider_cap(provider)
        if cap is not None and amount:
            lines.append(f"   · tope propio USD {format_usd(cap)} (quedan USD {format_usd(max(cap - amount, 0))})")
    pct = int(total * 100 / budget) if budget else 0
    lines += ["", f"*Total sin Apify: USD {format_usd(total)} de {format_usd(budget)}* ({pct}%)", budget_status(total, budget, hard_stop)]
    return "\n".join(lines)


@router.command("gasto", "Gasto del mes por proveedor")
def gasto(ctx: Context) -> None:
    try:
        text = render_gasto(timezone.now())
    except Exception:
        log.exception("/gasto: no se pudo calcular el gasto")
        text = "⚠️ No pude calcular el gasto ahora (mirá los logs)."
    ctx.reply(text)
