"""El radar aprende de lo que Ulises le dice que no mire (2026-12).

- **Cuentas de la competencia** (`CuentaReferencia`): "Dejar de mirar" la pausa con el motivo; el
  radar ya no la lee (menos gasto de Apify) y sus posts no entran al brief ni al panel.
- **Cuentas de los virales** (`Tendencia.cuenta`): "No es de mi rubro" la ignora para siempre
  (`Ignorado`): no se guarda en las próximas lecturas ni llega a las ideas y guiones.
- **Patrón**: si `MINIMO_HASHTAG` cuentas ignoradas vinieron del mismo hashtag, ese hashtag trae
  ruido: el panel propone dejar de buscarlo. Confirmado, `tendencias.hashtags()` lo saltea (menos
  resultados de Apify, que se pagan por resultado).

Sin IA y sin gasto. Todo se puede deshacer desde Radar y tendencias.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from django.db import transaction

from .models import CuentaReferencia, Ignorado

MINIMO_HASHTAG = 3
I = Ignorado.Tipo


def _limpio(valor: str) -> str:
    return (valor or "").strip().lstrip("@#").lower()[:100]


def cuentas_ignoradas() -> set[str]:
    return set(Ignorado.objects.filter(tipo=I.CUENTA).values_list("valor", flat=True))


def hashtags_ignorados() -> set[str]:
    return set(Ignorado.objects.filter(tipo=I.HASHTAG).values_list("valor", flat=True))


def ignorar(tipo: str, valor: str, motivo: str = "", fuente: str = "") -> Ignorado:
    if tipo not in I.values or not _limpio(valor):
        raise ValueError("Nada para ignorar")
    obj, _ = Ignorado.objects.update_or_create(
        tipo=tipo, valor=_limpio(valor),
        defaults={"motivo": (motivo or "").strip()[:300], "fuente": (fuente or "").strip()[:120]},
    )
    return obj


def dejar_de_ignorar(pk: int) -> None:
    Ignorado.objects.filter(pk=pk).delete()


def pausar_cuenta(cuenta: CuentaReferencia, motivo: str = "") -> CuentaReferencia:
    motivo = (motivo or "").strip()[:300]
    with transaction.atomic():
        cuenta.activa = False
        if motivo:
            cuenta.notas = (f"{cuenta.notas}\n" if cuenta.notas else "") + f"Pausada: {motivo}"
        cuenta.save(update_fields=["activa", "notas"])
    return cuenta


def reactivar_cuenta(cuenta: CuentaReferencia) -> CuentaReferencia:
    cuenta.activa = True
    cuenta.save(update_fields=["activa"])
    return cuenta


def hashtags_con_ruido() -> list[dict[str, Any]]:
    """Hashtags que trajeron varias cuentas que ignoraste y que todavía se buscan."""
    ya = hashtags_ignorados()
    cuenta = Counter(
        f for f in Ignorado.objects.filter(tipo=I.CUENTA).exclude(fuente="").values_list("fuente", flat=True)
    )
    return [
        {"hashtag": h.lstrip("#"), "cuentas": n}
        for h, n in cuenta.most_common() if n >= MINIMO_HASHTAG and h.lstrip("#").lower() not in ya
    ]
