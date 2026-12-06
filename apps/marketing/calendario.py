"""Cuándo publicar (2026-12): qué días y horas rinden, sin IA.

La API de Instagram ya no da la actividad de los seguidores por hora (las métricas de cuenta son
por día), así que el puntaje de cada día y franja horaria sale de tres fuentes, de más a menos peso:

1. **Propio** (`PublicacionIG`, últimos `CALENDARIO_DIAS` días): (envíos × 2 + guardados + likes +
   comentarios) / alcance de cada publicación, dividido por la mediana de todas → 1,0 = normal.
2. **Competencia** (`PostReferencia` con `factor`): cuánto rindió cada post contra la mediana de su
   cuenta, según el día y la hora en que salió.
3. **Punto de partida** (`PRIORES`): una hipótesis razonable para comercios y pymes de Argentina
   (mediodía y después de las 19 h en días hábiles; fin de semana más flojo). No es un dato: pesa
   como `PESO_PRIOR` publicaciones y se diluye a medida que entran datos reales.

Cada publicación propia cuenta `PESO_PROPIO` veces; cada post de la competencia, una.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import time, timedelta
from typing import Any

from django.conf import settings
from django.utils import timezone

from .models import PostReferencia, PublicacionIG

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
FRANJAS = [8, 10, 12, 14, 17, 19, 21]  # hora de inicio de cada franja (hasta la siguiente)
PESO_PRIOR = 3.0
PESO_PROPIO = 2.0

# Hipótesis de partida (multiplicador sobre 1,0) por día y franja.
_DIA_BASE = [1.0, 1.05, 1.05, 1.05, 0.95, 0.8, 0.75]
_FRANJA_BASE = {8: 0.85, 10: 0.9, 12: 1.1, 14: 0.9, 17: 0.95, 19: 1.15, 21: 1.05}
PRIORES = {(d, f): round(_DIA_BASE[d] * _FRANJA_BASE[f], 3) for d in range(7) for f in FRANJAS}


def franja_de(hora: int) -> int:
    actual = FRANJAS[0]
    for f in FRANJAS:
        if hora >= f:
            actual = f
    return actual


def _tasa(p: PublicacionIG) -> float | None:
    if not p.alcance:
        return None
    return ((p.compartidos or 0) * 2 + (p.guardados or 0) + (p.likes or 0) + (p.comentarios or 0)) / p.alcance


def _muestras() -> dict[tuple[int, int], list[tuple[float, float, str]]]:
    """{(día, franja): [(factor, peso, fuente)]}."""
    dias = int(getattr(settings, "CALENDARIO_DIAS", 120))
    desde = timezone.now() - timedelta(days=dias)
    out: dict[tuple[int, int], list[tuple[float, float, str]]] = defaultdict(list)

    propias = [(p, t) for p in PublicacionIG.objects.filter(fecha__gte=desde) if p.fecha and (t := _tasa(p)) is not None]
    if len(propias) >= 3:
        mediana = statistics.median(t for _, t in propias) or None
        if mediana:
            for p, t in propias:
                local = timezone.localtime(p.fecha)
                out[(local.weekday(), franja_de(local.hour))].append((t / mediana, PESO_PROPIO, "propio"))

    for p in PostReferencia.objects.filter(fecha__gte=desde).exclude(factor=None):
        local = timezone.localtime(p.fecha)
        out[(local.weekday(), franja_de(local.hour))].append((min(p.factor, 5.0), 1.0, "competencia"))
    return out


def puntajes() -> dict[tuple[int, int], dict[str, Any]]:
    """{(día 0-6, franja): {"puntaje", "n", "fuente"}} para las 49 combinaciones."""
    muestras = _muestras()
    tabla = {}
    for clave, prior in PRIORES.items():
        filas = muestras.get(clave, [])
        peso = sum(w for _, w, _ in filas)
        valor = (prior * PESO_PRIOR + sum(f * w for f, w, _ in filas)) / (PESO_PRIOR + peso)
        fuentes = {s for _, _, s in filas}
        fuente = "propio" if "propio" in fuentes else ("competencia" if fuentes else "default")
        tabla[clave] = {"puntaje": round(valor, 3), "n": len(filas), "fuente": fuente}
    return tabla


def mejor_franja(dia: int, tabla: dict | None = None) -> tuple[int, dict[str, Any]]:
    tabla = tabla or puntajes()
    return max(((f, tabla[(dia, f)]) for f in FRANJAS), key=lambda x: x[1]["puntaje"])


def puntaje_dia(dia: int, tabla: dict | None = None) -> float:
    """El día vale lo que su mejor franja (se publica una vez por día)."""
    return mejor_franja(dia, tabla)[1]["puntaje"]


def mejores_horarios(n: int = 5, tabla: dict | None = None) -> list[dict[str, Any]]:
    tabla = tabla or puntajes()
    orden = sorted(tabla.items(), key=lambda kv: -kv[1]["puntaje"])[:n]
    return [
        {"dia": DIAS[d], "hora": f"{f:02d}:00", "puntaje": v["puntaje"], "fuente": v["fuente"], "muestras": v["n"]}
        for (d, f), v in orden
    ]


def hora(franja: int) -> time:
    return time(franja, 0)


def resumen_datos() -> dict[str, int]:
    m = _muestras()
    filas = [s for lista in m.values() for s in lista]
    return {
        "publicaciones_propias": sum(1 for _, _, s in filas if s == "propio"),
        "posts_competencia": sum(1 for _, _, s in filas if s == "competencia"),
    }
