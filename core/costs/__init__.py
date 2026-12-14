"""Guard de presupuesto: todo gasto de API pasa por acá (tarea 0.2).

Uso:

    from core import costs
    from core.contracts import BudgetExceeded

    if not costs.allow("anthropic:haiku", est):
        raise BudgetExceeded("sin presupuesto para Haiku")
    ...
    costs.track("anthropic:haiku", "score_leads", usd_real, input_tokens=1200)

Claves de proveedor aceptadas (`PROVIDER_KEYS`):

- `anthropic:haiku`  -> techo `MONTHLY_BUDGET_USD` (10)
- `anthropic:sonnet` -> techo `BUDGET_HARD_STOP_USD` (9)
- `anthropic`        -> igual que `anthropic:sonnet` (sin modelo = caso caro)
- `google_places`    -> techo `BUDGET_HARD_STOP_USD`
- `vapi`             -> histórico (la voz se eliminó); solo para filas viejas, techo `BUDGET_HARD_STOP_USD`
- `apify`            -> solo su tope propio `APIFY_TOPE_MENSUAL_USD` (scraping de Instagram, Fase 5)

`allow(key, est)` es True si `gastado_mes + est < techo`. El mes es el calendario de
`America/Argentina/Cordoba`. Montos en `Decimal` con 6 decimales.

Topes propios (`provider_cap`): `apify` tiene su propio tope, `APIFY_TOPE_MENSUAL_USD` (5), y se
rige SOLO por él: su gasto no cuenta para el techo general y el techo general no lo frena (es
plata del crédito de Apify, no del presupuesto de Anthropic). El techo general (9/10) mide
únicamente a los proveedores sin tope propio (en la práctica Anthropic): `month_total_general()`.
`month_total()` y `month_by_provider()` siguen informando a todos (paneles, brief, /gasto).

Concurrencia: `allow()` y `track()` no son atómicos entre sí; dos procesos pueden pasar
`allow()` a la vez y sumar un poco por encima del techo. Aceptable para un solo usuario;
el margen entre USD 9 y 10 absorbe ese desvío.

El modelo Django (`ApiCost`) se importa perezosamente dentro de cada función, así este
módulo se puede importar antes de que las apps estén cargadas.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

__all__ = [
    "PROVIDER_KEYS",
    "BASE_PROVIDERS",
    "TZ",
    "allow",
    "track",
    "month_total",
    "month_total_general",
    "month_total_for",
    "month_by_provider",
    "month_bounds",
    "limit_for",
    "provider_cap",
    "to_usd",
]

TZ = ZoneInfo("America/Argentina/Cordoba")
QUANT = Decimal("0.000001")

# clave -> (proveedor base guardado en DB, modelo o None, usa el techo mensual completo)
_KEYS: dict[str, tuple[str, str | None, bool]] = {
    "anthropic:haiku": ("anthropic", "haiku", True),
    "anthropic:sonnet": ("anthropic", "sonnet", False),
    "anthropic": ("anthropic", None, False),
    "google_places": ("google_places", None, False),
    "vapi": ("vapi", None, False),
    "apify": ("apify", None, False),
    "elevenlabs": ("elevenlabs", None, False),
}
PROVIDER_KEYS: tuple[str, ...] = tuple(_KEYS)
BASE_PROVIDERS: tuple[str, ...] = ("anthropic", "google_places", "vapi", "apify", "elevenlabs")


def _parse_key(proveedor: str) -> tuple[str, str | None, bool]:
    try:
        return _KEYS[proveedor]
    except (KeyError, TypeError):
        raise ValueError(
            f"proveedor desconocido: {proveedor!r}; usar uno de {', '.join(PROVIDER_KEYS)}"
        ) from None


def to_usd(value: Any) -> Decimal:
    """Convierte int/float/str/Decimal a `Decimal` con 6 decimales. Rechaza negativos,
    NaN, infinito y bool (`ValueError`). Los float pasan por `str` para no arrastrar
    ruido binario (`0.1` -> `0.100000`)."""
    if isinstance(value, bool):
        raise ValueError("monto inválido: bool")
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"monto inválido: {value!r}")
        value = repr(value)
    try:
        d = Decimal(str(value).strip()) if not isinstance(value, Decimal) else value
    except (InvalidOperation, ValueError):
        raise ValueError(f"monto inválido: {value!r}") from None
    if not d.is_finite():
        raise ValueError(f"monto inválido: {value!r}")
    if d < 0:
        raise ValueError(f"monto negativo: {value!r}")
    return d.quantize(QUANT, rounding=ROUND_HALF_UP)


def _setting_usd(name: str, default: str) -> Decimal:
    from django.conf import settings

    return to_usd(getattr(settings, name, default))


def limit_for(proveedor: str) -> Decimal:
    """Techo mensual que aplica a la clave: `MONTHLY_BUDGET_USD` para Haiku,
    `BUDGET_HARD_STOP_USD` para el resto."""
    _, _, full_budget = _parse_key(proveedor)
    if full_budget:
        return _setting_usd("MONTHLY_BUDGET_USD", "10")
    return _setting_usd("BUDGET_HARD_STOP_USD", "9")


# Proveedor base -> (setting del tope propio, default). Lo que no está solo tiene el general.
_PROVIDER_CAPS: dict[str, tuple[str, str]] = {
    "apify": ("APIFY_TOPE_MENSUAL_USD", "5"),
    # Voz de los reels: plan de ElevenLabs aparte del presupuesto de Anthropic.
    "elevenlabs": ("ELEVENLABS_TOPE_MENSUAL_USD", "6"),
}


def provider_cap(base: str) -> Decimal | None:
    """Tope mensual propio de un proveedor base (`apify`), o `None` si no tiene."""
    if base not in _PROVIDER_CAPS:
        return None
    name, default = _PROVIDER_CAPS[base]
    return _setting_usd(name, default)


def month_bounds(now: datetime | None = None) -> tuple[datetime, datetime]:
    """[inicio, fin) del mes calendario de Córdoba que contiene `now` (aware)."""
    from django.utils import timezone

    local = (now or timezone.now()).astimezone(TZ)
    start = local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = (start + timedelta(days=32)).replace(day=1)
    return start, end


def _month_qs(now: datetime | None = None):
    from .models import ApiCost

    start, end = month_bounds(now)
    return ApiCost.objects.filter(fecha__gte=start, fecha__lt=end)


def month_total(now: datetime | None = None) -> Decimal:
    """Gasto total del mes calendario actual (Córdoba), en USD."""
    from django.db.models import Sum

    total = _month_qs(now).aggregate(t=Sum("usd"))["t"]
    return to_usd(total or 0)


def month_total_general(now: datetime | None = None) -> Decimal:
    """Gasto del mes de los proveedores SIN tope propio: lo que mide el techo general
    (`MONTHLY_BUDGET_USD` / `BUDGET_HARD_STOP_USD`). Excluye a los de `_PROVIDER_CAPS` (apify)."""
    from django.db.models import Sum

    qs = _month_qs(now).exclude(proveedor__in=list(_PROVIDER_CAPS))
    return to_usd(qs.aggregate(t=Sum("usd"))["t"] or 0)


def month_total_for(concepto: str, now: datetime | None = None) -> Decimal:
    """Gasto del mes calendario actual (Córdoba) de un solo `concepto` (ej. `work_plan`)."""
    from django.db.models import Sum

    total = _month_qs(now).filter(concepto=str(concepto)[:200]).aggregate(t=Sum("usd"))["t"]
    return to_usd(total or 0)


def month_by_provider(now: datetime | None = None) -> dict[str, Decimal]:
    """Gasto del mes por proveedor base. Siempre trae `anthropic`, `google_places`,
    `vapi` y `apify` (0 si no hubo gasto)."""
    from django.db.models import Sum

    out = {p: Decimal("0.000000") for p in BASE_PROVIDERS}
    for row in _month_qs(now).values("proveedor").annotate(t=Sum("usd")):
        out[row["proveedor"]] = to_usd(row["t"] or 0)
    return out


def allow(proveedor: str, estimado_usd: Any = 0) -> bool:
    """True si se puede gastar `estimado_usd` con esa clave este mes.

    Con tope propio (`provider_cap`, ej. `apify`) manda solo ese tope: False si lo que gastó ese
    proveedor + estimado lo alcanza; el techo general no aplica. Para el resto, False si
    `month_total_general() + estimado >= limit_for(proveedor)`: con USD 9 gastados se apagan
    `vapi`, `anthropic:sonnet`, `anthropic` y `google_places`; `anthropic:haiku` sigue hasta USD 10.
    Lanza `ValueError` con clave desconocida o monto inválido.
    """
    base, _, _ = _parse_key(proveedor)
    estimado = to_usd(estimado_usd)
    cap = provider_cap(base)
    if cap is not None:
        return month_by_provider()[base] + estimado < cap
    return month_total_general() + estimado < limit_for(proveedor)


def track(proveedor: str, concepto: str, usd: Any, **metadata: Any):
    """Registra un gasto real y devuelve el `ApiCost` creado.

    En la columna `proveedor` se guarda el proveedor base (`anthropic`); el modelo
    (`haiku`/`sonnet`) va en `metadata["modelo"]`. `metadata` debe ser JSON-serializable.
    Registra aunque se pase del techo (el gasto ya ocurrió).
    """
    from .models import ApiCost

    base, modelo, _ = _parse_key(proveedor)
    meta = dict(metadata)
    if modelo is not None:
        meta.setdefault("modelo", modelo)
    return ApiCost.objects.create(
        proveedor=base, concepto=str(concepto)[:200], usd=to_usd(usd), metadata=meta
    )
