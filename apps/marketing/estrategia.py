"""Estrategia de contenido (determinística, sin LLM): no repetir, aprender sin saturar.

No repetir (S2)
    `similitud(idea_a, tema_a, idea_b, tema_b)` ∈ [0, 1]: normaliza (minúsculas, sin acentos ni signos) y toma el máximo de
    (a) Jaccard de los tokens de idea + tema (sin palabras vacías) y (b) la razón de `difflib` sobre
    el texto normalizado de la idea sola. Dos textos se consideran repetidos desde
    `UMBRAL_SIMILITUD` (0,75). `parecidas(pieza)` lista las piezas existentes que lo superan (para
    avisar en el panel) y `filtrar_ideas` descarta las ideas parecidas a una pieza o a otra del lote.

Aprender sin saturar (S4)
    `ranking()` promedia `puntaje()` por pilar/formato/objetivo (piezas publicadas o programadas con
    métricas). `datos_suficientes()` es falso hasta tener piezas con métricas que abarquen
    `SEMANAS_MIN` (8) semanas: hasta entonces `mix()` es todo explorar y rota hacia lo menos usado.
    Con datos, `mix(n)` = ~70 % explotar / ~30 % explorar: explorar = 0,3·n redondeado (.5 hacia
    arriba), al menos 1 si n ≥ 2 (5 → 3 explotar / 2 explorar).
    Los reels (hechos a mano por Ulises) no se tienen en cuenta en nada de esto: ni similitud, ni ranking,
    ni mix, ni temas; `filtrar_ideas` descarta cualquier idea con formato reel.
    Antisaturación: nunca más de 2 piezas consecutivas con el mismo tema. `temas_recientes()` da los
    temas de las últimas `TEMAS_RECIENTES` piezas con fecha; una idea cuyo tema es el de las dos
    últimas piezas (consecutivas) se descarta, contando también las ideas ya aceptadas del lote.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from apps.estudio.models import PiezaContenido
from apps.marketing.contexto import FORMATO_EXCLUIDO
from core.contracts.ideas import FORMATOS, OBJETIVOS, PILARES

UMBRAL_SIMILITUD = 0.75
SEMANAS_MIN = 8
PROPORCION_EXPLORAR = 0.3
TEMAS_RECIENTES = 6
MAX_CONSECUTIVOS = 2
ESTADOS_CON_METRICAS = (PiezaContenido.Estado.PUBLICADO, PiezaContenido.Estado.PROGRAMADO)

_VACIAS = frozenset("de la el que los las una uno por con para tu tus sin del al en y o a es se un lo mas como si te le".split())


def piezas_que_cuentan():
    """Piezas que el agente tiene en cuenta: todas menos los reels (hechos a mano, no se toman en cuenta)."""
    return PiezaContenido.objects.exclude(formato=FORMATO_EXCLUIDO)


# --- similitud --------------------------------------------------------------------


def normalizar(texto: str) -> str:
    base = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", base).strip()


def _tokens(texto: str) -> set[str]:
    return {t for t in normalizar(texto).split() if t not in _VACIAS and len(t) > 2}


def similitud(idea_a: str, tema_a: str, idea_b: str, tema_b: str) -> float:
    ta, tb = _tokens(f"{idea_a} {tema_a}"), _tokens(f"{idea_b} {tema_b}")
    jaccard = len(ta & tb) / len(ta | tb) if ta | tb else 0.0
    ratio = difflib.SequenceMatcher(None, normalizar(idea_a), normalizar(idea_b)).ratio()
    return max(jaccard, ratio)


def _mas_parecida(idea: str, tema: str, otras: list[tuple[str, str]]) -> float:
    return max((similitud(idea, tema, i, t) for i, t in otras), default=0.0)


def parecidas(pieza: PiezaContenido, umbral: float = UMBRAL_SIMILITUD) -> list[tuple[PiezaContenido, float]]:
    """Piezas existentes (sin `pieza`) con similitud ≥ `umbral`, la más parecida primero."""
    res = []
    for otra in piezas_que_cuentan().exclude(pk=pieza.pk):
        s = similitud(pieza.idea, pieza.tema, otra.idea, otra.tema)
        if s >= umbral:
            res.append((otra, round(s, 3)))
    return sorted(res, key=lambda x: -x[1])


# --- ranking y mix ----------------------------------------------------------------


def _con_metricas() -> list[tuple[PiezaContenido, float]]:
    out = []
    for p in piezas_que_cuentan().filter(estado__in=ESTADOS_CON_METRICAS):
        puntaje = p.puntaje()
        if puntaje is not None:
            out.append((p, puntaje))
    return out


def ranking() -> dict[str, dict[str, dict[str, float | int]]]:
    """`{pilar|formato|objetivo: {valor: {"promedio": x, "cantidad": n}}}` solo con piezas medidas."""
    acum: dict[str, dict[str, list[float]]] = {"pilar": defaultdict(list), "formato": defaultdict(list), "objetivo": defaultdict(list)}
    for p, puntaje in _con_metricas():
        for dim in acum:
            valor = getattr(p, dim)
            if valor:
                acum[dim][valor].append(puntaje)
    return {
        dim: {v: {"promedio": round(sum(xs) / len(xs), 2), "cantidad": len(xs)} for v, xs in sorted(valores.items())}
        for dim, valores in acum.items()
    }


def _fecha_de(p: PiezaContenido) -> date | None:
    if p.fecha:
        return p.fecha
    return p.metricas_actualizadas.date() if p.metricas_actualizadas else None


def datos_suficientes() -> bool:
    """¿Hay piezas con métricas que abarquen al menos `SEMANAS_MIN` semanas?"""
    fechas = [f for p, _ in _con_metricas() if (f := _fecha_de(p))]
    return bool(fechas) and (max(fechas) - min(fechas)) >= timedelta(weeks=SEMANAS_MIN)


def mix(cantidad: int) -> dict[str, int]:
    cantidad = max(0, int(cantidad))
    if not datos_suficientes():
        return {"explotar": 0, "explorar": cantidad}
    explorar = int(cantidad * PROPORCION_EXPLORAR + 0.5)
    if cantidad >= 2:
        explorar = max(1, explorar)
    return {"explotar": cantidad - explorar, "explorar": explorar}


def menos_usados() -> dict[str, list[str]]:
    """Pilares y formatos de menos a más usados en las piezas existentes (para rotar)."""
    usos = {"pilar": defaultdict(int), "formato": defaultdict(int)}
    for pilar, formato in piezas_que_cuentan().values_list("pilar", "formato"):
        usos["pilar"][pilar] += 1
        usos["formato"][formato] += 1
    return {
        "pilares": sorted(PILARES, key=lambda v: (usos["pilar"][v], PILARES.index(v))),
        "formatos": sorted(FORMATOS, key=lambda v: (usos["formato"][v], FORMATOS.index(v))),
    }


# --- antisaturación ---------------------------------------------------------------


def _ultimas_con_fecha(n: int) -> list[PiezaContenido]:
    return list(piezas_que_cuentan().exclude(fecha=None).order_by("-fecha", "-id")[:n])


def temas_recientes(n: int = TEMAS_RECIENTES) -> list[str]:
    """Temas de las últimas `n` piezas por fecha (la más reciente primero), sin vacíos."""
    return [p.tema for p in _ultimas_con_fecha(n) if p.tema]


def _mejores_valores() -> set[str]:
    """Valores de pilar/formato en la mitad superior (por promedio) de su ranking."""
    mejores: set[str] = set()
    rk = ranking()
    for dim in ("pilar", "formato"):
        orden = sorted(rk[dim].items(), key=lambda kv: -kv[1]["promedio"])
        mejores.update(v for v, _ in orden[: (len(orden) + 1) // 2])
    return mejores


def _grupo(idea: dict[str, Any], mejores: set[str]) -> str:
    """explotar si su pilar o su formato está entre los mejores del ranking; si no, explorar."""
    return "explotar" if idea.get("pilar") in mejores or idea.get("formato") in mejores else "explorar"


def filtrar_ideas(ideas: list[dict[str, Any]], cantidad: int | None = None) -> tuple[list[dict[str, Any]], list[tuple[dict[str, Any], str]]]:
    """(aceptadas, descartadas con su motivo). Descarta ideas parecidas a una pieza existente o a una
    aceptada antes en el lote, y las que harían 3 piezas seguidas con el mismo tema."""
    existentes = [(i, t) for i, t in piezas_que_cuentan().values_list("idea", "tema")]
    secuencia = [normalizar(p.tema) for p in reversed(_ultimas_con_fecha(MAX_CONSECUTIVOS))]  # cronológico
    aceptadas: list[dict[str, Any]] = []
    descartadas: list[tuple[dict[str, Any], str]] = []
    lote: list[tuple[str, str]] = []
    topes = mix(cantidad if cantidad is not None else len(ideas)) if datos_suficientes() else None
    mejores = _mejores_valores() if topes else {}
    cuenta = {"explotar": 0, "explorar": 0}
    for idea in ideas:
        if cantidad is not None and len(aceptadas) >= cantidad:
            break
        if idea.get("formato") == FORMATO_EXCLUIDO:
            descartadas.append((idea, "formato reel: el agente no propone reels"))
            continue
        texto, tema = str(idea.get("idea", "")), str(idea.get("tema", ""))
        if _mas_parecida(texto, tema, existentes) >= UMBRAL_SIMILITUD:
            descartadas.append((idea, "parecida a una pieza que ya existe"))
            continue
        if _mas_parecida(texto, tema, lote) >= UMBRAL_SIMILITUD:
            descartadas.append((idea, "parecida a otra idea del lote"))
            continue
        clave = normalizar(tema)
        ultimas = secuencia[-MAX_CONSECUTIVOS:]
        if clave and len(ultimas) == MAX_CONSECUTIVOS and all(t == clave for t in ultimas):
            descartadas.append((idea, f"más de {MAX_CONSECUTIVOS} piezas consecutivas con el tema «{tema}»"))
            continue
        if topes is not None:
            grupo = _grupo(idea, mejores)
            if cuenta[grupo] >= topes[grupo]:
                descartadas.append((idea, f"ya se llegó al tope de ideas para {grupo} de esta tanda"))
                continue
            cuenta[grupo] += 1
        aceptadas.append(idea)
        lote.append((texto, tema))
        secuencia.append(clave)
    return aceptadas, descartadas
