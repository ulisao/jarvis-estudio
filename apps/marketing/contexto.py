"""Contexto que viaja al LLM: datos del estudio (a mano) y resúmenes de las piezas existentes."""

from __future__ import annotations

import json
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from typing import Any

from django.conf import settings

from apps.estudio.models import PiezaContenido

CONTEXTO_JSON = Path(__file__).resolve().parent / "contexto_estudio.json"
PIEZAS_MAX = 80  # piezas existentes que viajan al modelo (las más recientes)


def public_dir() -> Path:
    """`public/` del render: los assets permitidos son relativos a esta carpeta."""
    return Path(settings.BASE_DIR) / "apps" / "marketing" / "remotion" / "public"


@lru_cache(maxsize=1)
def _cargar() -> dict[str, Any]:
    return json.loads(CONTEXTO_JSON.read_text(encoding="utf-8"))


def contexto_estudio() -> dict[str, Any]:
    """Servicios, planes, trabajos reales y assets permitidos (`contexto_estudio.json`)."""
    return deepcopy(_cargar())


def piezas_existentes(excluir_id: int | None = None, cap: int = PIEZAS_MAX) -> list[dict[str, str]]:
    """Resumen `{idea, tema, formato}` de las `cap` piezas más recientes, sin la `excluir_id`."""
    qs = PiezaContenido.objects.all()
    if excluir_id is not None:
        qs = qs.exclude(pk=excluir_id)
    return [
        {"idea": idea, "tema": tema, "formato": formato}
        for idea, tema, formato in qs.order_by("-id").values_list("idea", "tema", "formato")[:cap]
    ]


def contexto_guion(pieza: PiezaContenido) -> dict[str, Any]:
    ctx = contexto_estudio()
    ctx["piezas_existentes"] = piezas_existentes(excluir_id=pieza.pk)
    return ctx
