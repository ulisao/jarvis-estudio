"""Validación de una idea de pieza (agente de marketing).

Compartida por el LLM (Haiku) y el pipeline, para que ambos acepten lo mismo.

    errores = validar_idea(idea)   # [] = válida
"""

from __future__ import annotations

from typing import Any

PILARES = ("educacion", "demostracion", "persona", "confianza")
# Reel = reel animado con voz que genera el agente (2026-12); los hablados los graba Ulises aparte.
FORMATOS = ("carrusel", "historia", "reel")
OBJETIVOS = ("descubrimiento", "utilidad", "confianza", "negocio")
MAX_IDEA = 120
MAX_TEMA = 40
MAX_POR_QUE = 200

_TEXTOS = {"idea": MAX_IDEA, "tema": MAX_TEMA, "por_que": MAX_POR_QUE}
_ENUMS = {"pilar": PILARES, "formato": FORMATOS, "objetivo": OBJETIVOS}
CAMPOS = ("idea", "pilar", "formato", "objetivo", "tema", "por_que")


def validar_idea(idea: Any) -> list[str]:
    """Errores de una idea (lista vacía = válida). Mensajes en el estilo de `validar_guion`."""
    if not isinstance(idea, dict):
        return ["idea: debe ser un objeto"]
    errores: list[str] = []
    for campo in CAMPOS:
        if campo not in idea:
            errores.append(f'idea: falta el campo "{campo}"')
            continue
        valor = idea[campo]
        if campo in _ENUMS:
            if valor not in _ENUMS[campo]:
                errores.append(f"{campo}: valor no permitido (válidos: {', '.join(_ENUMS[campo])})")
        elif not isinstance(valor, str) or not valor.strip():
            errores.append(f"{campo}: no puede estar vacío")
        elif len(valor) > _TEXTOS[campo]:
            errores.append(f"{campo}: texto demasiado largo (máximo {_TEXTOS[campo]} caracteres)")
    for campo in idea:
        if campo not in CAMPOS:
            errores.append(f'idea: campo extra no permitido "{campo}"')
    return errores
