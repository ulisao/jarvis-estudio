"""Validación de guiones de reel/carrusel/historia (12.0).

Fuente única: `apps/marketing/remotion/guion.schema.json`. Además del schema aplica las
mismas reglas entre campos que `apps/marketing/remotion/src/guion/validar.mjs` (el validador
de Node del render); los mensajes son los mismos. Única diferencia: que el asset exista en
disco es opcional (`assets_dir`).

    errores = validar_guion(data)   # [] = válido
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

NARRACION_PARECIDA = 0.5  # pares de palabras seguidas en común (sobre la más corta): desde ahí "dicen lo mismo"
REEL_MIN_S = 15
REEL_MAX_S = 60
SOLO_REEL = ("numero", "frase", "tarjeta", "barras", "comparacion", "chat", "pasos", "navegador", "lista", "presentador")  # escenas animadas
CARRUSEL_MIN = 3
CARRUSEL_MAX = 8
HISTORIA_MIN = 1
HISTORIA_MAX = 4
_SCHEMA_REL = Path("apps") / "marketing" / "remotion" / "guion.schema.json"


def _base_dir() -> Path:
    try:
        from django.conf import settings

        return Path(settings.BASE_DIR)
    except Exception:  # Django sin configurar
        return Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def _load() -> tuple[dict[str, Any], Draft202012Validator, dict[str, Draft202012Validator]]:
    import json

    schema = json.loads((_base_dir() / _SCHEMA_REL).read_text(encoding="utf-8"))
    defs = schema["$defs"]
    # El schema completo, pero sin las escenas: cada una se valida contra su componente.
    raiz = json.loads(json.dumps(schema))
    raiz["properties"]["escenas"]["items"] = {"type": "object"}
    porcomp = {
        name: Draft202012Validator({"$defs": defs, "$ref": f"#/$defs/{name}"})
        for name in ("portada", "placa", "celular", "captura", "cierre", *SOLO_REEL)
    }
    return schema, Draft202012Validator(raiz), porcomp


def _ruta(path: list[Any]) -> str:
    partes: list[str] = []
    for i, p in enumerate(path):
        if p == "escenas":
            continue
        partes.append(f"escena {int(p) + 1}" if i and path[i - 1] == "escenas" else str(p))
    return " > ".join(partes) if partes else "guion"


def _mensaje(e: Any, prefijo: list[Any]) -> list[str]:
    donde = _ruta(prefijo + list(e.absolute_path if not prefijo else e.path))
    v, val = e.validator, e.validator_value
    if v == "maxLength":
        return [f"{donde}: texto demasiado largo (máximo {val} caracteres)"]
    if v == "minLength":
        return [f"{donde}: no puede estar vacío"]
    if v == "additionalProperties":
        return [f'{donde}: campo no permitido "{n}"' for n in re.findall(r"'([^']+)'", e.message)]
    if v == "required":
        m = re.match(r"'(.*)' is a required property", e.message)
        return [f'{donde}: falta el campo "{m.group(1) if m else e.message}"']
    if v == "pattern":
        return [f"{donde}: formato inválido (debe cumplir {val})"]
    if v == "const":
        return [f"{donde}: debe ser {val!r}"]
    if v == "enum":
        return [f"{donde}: valor no permitido (válidos: {', '.join(map(str, val))})"]
    if v == "anyOf":
        return [f'{donde}: necesita "imagen" o "titulo"']
    if v == "oneOf":
        return [f"{donde}: debe tener exactamente uno de los campos alternativos (texto/items o imagen/video)"]
    if v in ("minItems", "maxItems"):
        return [f"{donde}: cantidad de elementos fuera de rango (límite {val})"]
    if v in ("minimum", "maximum"):
        return [f"{donde}: fuera de rango ({e.message})"]
    return [f"{donde}: {e.message}"]


def validar_guion(data: Any, assets_dir: Path | None = None) -> list[str]:
    """Errores de un guion (lista vacía = válido). Con `assets_dir` también exige que los assets
    `assets/trabajos/...` existan bajo esa carpeta (`grabacion.mp4|mov` nunca se exige)."""
    _, raiz, porcomp = _load()
    errores: list[str] = []

    def agregar(msgs: list[str]) -> None:
        for m in msgs:
            if m not in errores:
                errores.append(m)

    for e in sorted(raiz.iter_errors(data), key=lambda x: list(map(str, x.absolute_path))):
        agregar(_mensaje(e, []))

    if isinstance(data, dict) and isinstance(data.get("escenas"), list):
        formato, escenas = data.get("formato"), data["escenas"]
        for i, esc in enumerate(escenas):
            if not isinstance(esc, dict):
                agregar([f"escena {i + 1}: debe ser un objeto"])
                continue
            comp = esc.get("componente")
            if comp not in porcomp:
                agregar([f"escena {i + 1}: componente desconocido o inválido ({comp!r})"])
                continue
            for e in porcomp[comp].iter_errors(esc):
                agregar(_mensaje(e, ["escenas", i]))

        if formato == "reel":
            total = 0.0
            for i, esc in enumerate(escenas):
                if not isinstance(esc, dict):
                    continue
                if "duracion_s" not in esc:
                    agregar([f'escena {i + 1}: en un reel falta "duracion_s"'])
                # Con voz (audio) o narración, los subtítulos salen de lo que se dice.
                if "subtitulo" not in esc and not data.get("audio") and not esc.get("narracion"):
                    agregar([f'escena {i + 1}: en un reel falta "subtitulo"'])
                d = esc.get("duracion_s")
                if isinstance(d, (int, float)) and not isinstance(d, bool):
                    total += d
            if total < REEL_MIN_S or total > REEL_MAX_S:
                agregar([f"reel: la duración total es {total:g} s y debe estar entre {REEL_MIN_S} y {REEL_MAX_S} s"])
            agregar(_narraciones_repetidas(escenas))
        elif formato == "carrusel":
            for i, esc in enumerate(escenas):
                if not isinstance(esc, dict):
                    continue
                for campo in ("duracion_s", "subtitulo", "narracion", "transicion"):
                    if campo in esc:
                        agregar([f'escena {i + 1}: un carrusel no admite "{campo}"'])
                if esc.get("componente") in SOLO_REEL:
                    agregar([f'escena {i + 1}: el componente "{esc["componente"]}" es solo para reels'])
            if not CARRUSEL_MIN <= len(escenas) <= CARRUSEL_MAX:
                agregar([f"carrusel: tiene {len(escenas)} escenas y debe tener entre {CARRUSEL_MIN} y {CARRUSEL_MAX}"])
        elif formato == "historia":
            for i, esc in enumerate(escenas):
                if not isinstance(esc, dict):
                    continue
                for campo in ("duracion_s", "subtitulo", "narracion", "transicion"):
                    if campo in esc:
                        agregar([f'escena {i + 1}: una historia no admite "{campo}"'])
                if esc.get("componente") in SOLO_REEL:
                    agregar([f'escena {i + 1}: el componente "{esc["componente"]}" es solo para reels'])
            if not HISTORIA_MIN <= len(escenas) <= HISTORIA_MAX:
                agregar([f"historia: tiene {len(escenas)} escenas y debe tener entre {HISTORIA_MIN} y {HISTORIA_MAX}"])

        if formato != "reel" and "audio" in data:
            agregar(['guion: solo un reel lleva "audio"'])
        if formato != "reel" and "concepto" in data:
            agregar(['guion: solo un reel lleva "concepto"'])

        if formato in ("reel", "carrusel"):
            for i, esc in enumerate(escenas):
                if isinstance(esc, dict) and "sticker" in esc:
                    agregar([f'escena {i + 1}: un {formato} no admite "sticker"'])

        if assets_dir is not None:
            for i, esc in enumerate(escenas):
                if not isinstance(esc, dict):
                    continue
                for campo in ("imagen", "video"):
                    valor = esc.get(campo)
                    if not isinstance(valor, str) or not valor.startswith("assets/trabajos/"):
                        continue
                    if ".." in valor.split("/") or not (Path(assets_dir) / valor).exists():
                        agregar([f'escena {i + 1}: el asset "{valor}" no existe en public/'])
    return errores


def _palabras(texto: str) -> set[tuple[str, str]]:
    """Pares de palabras seguidas: una frase repetida los comparte; dos frases que solo comparten
    palabras sueltas ("once", "cuarenta") no."""
    ws = re.findall(r"\w+", texto.lower())
    return set(zip(ws, ws[1:]))


def _narraciones_repetidas(escenas: list[Any]) -> list[str]:
    """2026-12-15: el presentador decía el CTA y la escena `cierre` lo volvía a decir: la voz
    repetía la misma frase dos veces seguidas. Cada cosa se dice una sola vez."""
    errores = []
    vistas: list[tuple[int, set[str]]] = []
    for i, esc in enumerate(escenas):
        if not isinstance(esc, dict) or not isinstance(esc.get("narracion"), str):
            continue
        ws = _palabras(esc["narracion"])
        if len(ws) < 4:
            continue
        for j, otras in vistas:
            if len(ws & otras) / min(len(ws), len(otras)) >= NARRACION_PARECIDA:
                errores.append(
                    f"escena {i + 1}: la narración repite lo que ya dice la escena {j + 1}; "
                    "cada frase se dice una sola vez (si el CTA ya lo dijo el presentador, el cierre dice otra cosa corta)"
                )
                break
        vistas.append((i, ws))
    return errores
