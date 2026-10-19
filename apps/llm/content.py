"""Generación de `content.json` para las plantillas de la Fábrica (3.I1).

Python puro (sin Django ni SDK; usa `jsonschema`). Lo usa `AnthropicLLMClient.generate_content`.

- Prompt por plantilla en `prompts/content_<kind>.md` (encabezado con `version`).
  Hay prompt para `landing`, `bot_whatsapp` y `recepcionista`; `ninguno` es
  `ValueError`.
- El system que ve el modelo es el prompt + el JSON Schema de la plantilla (fijo
  por plantilla, así entra en el prompt caching también en el reintento de 3.F4).
  El mensaje de usuario es la ficha del lead (`lead_context`) en JSON y, en un
  reintento, el error de validación anterior.
- La respuesta se parsea tolerante (```json fences, texto alrededor). Si no hay
  un objeto JSON, el contenido queda `{}` (3.F4 valida y reintenta con el error).
- Postproceso anti-invención (además del prompt), ver `sanitize`.
- Los campos requeridos que el modelo omitió se completan con `"[COMPLETAR]"`
  (ver `fill_missing_required`) para que Ulises los vea, y los opcionales con
  `"[COMPLETAR]"` donde el schema no lo admite (`precio`, `saludo`, `voz` del
  recepcionista) se sacan (ver `drop_invalid_completar`).
"""

from __future__ import annotations

import copy
import json
import logging
import re
import unicodedata
from typing import Any

import jsonschema

from core.contracts.types import ServiceKind

from .scoring import InvalidScore, Prompt, extract_json, load_prompt

logger = logging.getLogger(__name__)

COMPLETAR = "[COMPLETAR]"
# 6.I1: temas visuales de la landing (`diseno.tema`). Única fuente en apps/llm; tiene que
# coincidir con el enum de `templates_repo/landing/schema.json` (6.F1).
TEMAS = ("oscuro", "editorial", "calido", "color", "profesional", "tipografico")
FRASE_MAX = 160  # 7.I1: largo máximo de `textos.frase`
CONTENT_MAX_TOKENS = 4000  # un content.json de landing ronda 1000–1500 tokens
CONTENT_KINDS = (ServiceKind.LANDING, ServiceKind.BOT_WHATSAPP, ServiceKind.RECEPCIONISTA)

# Palabras de premios/certificaciones/récords. Un texto que las usa y cuya raíz no
# aparece en la ficha del lead se reemplaza entero por "[COMPLETAR]".
_AWARD_RE = re.compile(
    r"\b(premi(?:o|os|ad[oa]s?|acion(?:es)?)|galardon\w*|certificad[oa]s?|certificacion(?:es)?"
    r"|ganador(?:es|as?)?|distincion(?:es)?|numero uno|n[°º] ?1|los mejores de|el mejor de|la mejor de)\b"
)
_AWARD_KEYS = {"premios", "premio", "certificaciones", "certificados", "distinciones", "awards"}
_NUMBER_RE = re.compile(r"\d[\d.,]*")


def concepto_for(kind: ServiceKind | str) -> str:
    return f"content_{ServiceKind(kind).value}"


def load_content_prompt(kind: ServiceKind | str) -> Prompt:
    """Prompt de la plantilla. `ValueError` si `kind` no es una plantilla."""
    kind = ServiceKind(kind)
    if kind not in CONTENT_KINDS:
        raise ValueError(f"generate_content: {kind.value!r} no es una plantilla")
    return load_prompt(f"content_{kind.value}")


def system_text(prompt: Prompt, schema: dict[str, Any]) -> str:
    schema_json = json.dumps(schema, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return f"{prompt.text}\n\n## JSON Schema\n\n{schema_json}"


def user_message(lead_context: dict[str, Any], previous_error: str | None = None) -> str:
    ficha = json.dumps(lead_context, ensure_ascii=False, sort_keys=True, default=str, indent=1)
    text = f"Ficha del comercio:\n\n{ficha}\n\nDevolvé el content.json."
    if previous_error:
        text += (
            "\n\nTu respuesta anterior no validó contra el schema. Error:\n\n"
            f"{previous_error.strip()}\n\nCorregilo y devolvé el content.json completo."
        )
    return text


def parse_content(text: str) -> dict[str, Any]:
    """Objeto JSON de la respuesta, o `{}` si no hay uno válido."""
    try:
        data = extract_json(text)
    except InvalidScore as exc:
        logger.warning("generate_content: respuesta sin JSON válido (%s)", exc)
        return {}
    if not isinstance(data, dict):
        logger.warning("generate_content: la respuesta no es un objeto JSON")
        return {}
    return data


# --- anti-invención -------------------------------------------------------------


def _norm(text: str) -> str:
    """Minúsculas, sin tildes y con espacios colapsados."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(text.lower().split())


def context_text(lead_context: dict[str, Any]) -> str:
    return _norm(json.dumps(lead_context, ensure_ascii=False, default=str))


# Claves de la ficha que no pueden ser fuente de un precio (teléfonos, ids, urls).
_NO_PRICE_KEYS = {"telefono", "whatsapp", "phone", "place_id", "web", "web_check", "types", "url", "maps_url", "id", "lead_id"}


def price_source_text(value: Any, _key: str = "") -> str:
    """Textos de la ficha donde puede aparecer un precio real: solo valores de
    texto (no `rating` ni cantidades), sin teléfonos, urls ni ids."""
    if _key.lower() in _NO_PRICE_KEYS:
        return ""
    if isinstance(value, str):
        return _norm(value)
    if isinstance(value, dict):
        return " | ".join(filter(None, (price_source_text(v, str(k)) for k, v in value.items())))
    if isinstance(value, (list, tuple)):
        return " | ".join(filter(None, (price_source_text(v) for v in value)))
    return ""


def _numbers(text: str) -> set[str]:
    return {re.sub(r"[.,]", "", n) for n in _NUMBER_RE.findall(text)}


def price_is_literal(precio: Any, ctx: str) -> bool:
    """Un precio se conserva solo si viene de la ficha (`ctx` = `price_source_text`):
    el texto aparece tal cual, o tiene números y todos aparecen en la ficha
    (ej. "$1.500 el kilo" con la nota "kilo de pan a 1500")."""
    if not isinstance(precio, str) or not precio.strip() or precio.strip() == COMPLETAR:
        return False
    if _norm(precio) in ctx:
        return True
    nums = _numbers(precio)
    return bool(nums) and nums <= _numbers(ctx)


def _mentions_invented_award(text: str, ctx: str) -> bool:
    return any(m.group(0) not in ctx for m in _AWARD_RE.finditer(_norm(text)))


def _scrub_awards(value: Any, ctx: str, path: str, removed: list[str]) -> Any:
    if isinstance(value, str):
        if value != COMPLETAR and _mentions_invented_award(value, ctx):
            removed.append(path)
            return COMPLETAR
        return value
    if isinstance(value, list):
        return [_scrub_awards(v, ctx, f"{path}[{i}]", removed) for i, v in enumerate(value)]
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k.lower() in _AWARD_KEYS:
                removed.append(f"{path}.{k}".lstrip("."))
                continue
            out[k] = _scrub_awards(v, ctx, f"{path}.{k}".lstrip("."), removed)
        return out
    return value


def sanitize(
    content: dict[str, Any], lead_context: dict[str, Any], schema: dict[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    """Saca lo que la IA no puede saber, aunque el prompt lo prohíba:

    - `resenas`: siempre `[]` si la plantilla la tiene (las carga Ulises); si no, se saca.
    - `servicios[].precio`: se saca salvo que venga literal de `lead_context`.
    - Premios/certificaciones/récords: claves como `premios` se sacan y los textos que
      los mencionan (sin que estén en la ficha) pasan a `"[COMPLETAR]"`.

    Devuelve el contenido limpio y la lista de rutas tocadas (para el log)."""
    content = copy.deepcopy(content)
    ctx = context_text(lead_context)
    price_ctx = price_source_text(lead_context)
    removed: list[str] = []

    has_resenas = "resenas" in (schema.get("properties") or {})
    if content.get("resenas"):
        removed.append("resenas")
    if has_resenas:
        content["resenas"] = []
    else:
        content.pop("resenas", None)

    servicios = content.get("servicios")
    if isinstance(servicios, list):
        for i, srv in enumerate(servicios):
            if isinstance(srv, dict) and "precio" in srv and not price_is_literal(srv["precio"], price_ctx):
                del srv["precio"]
                removed.append(f"servicios[{i}].precio")

    content = _scrub_awards(content, ctx, "", removed)
    return content, removed


def drop_unusable_landing_fields(content: dict[str, Any], schema: dict[str, Any]) -> list[str]:
    """Defensa de la landing (5.I2), in place. Devuelve las rutas sacadas.

    - `galeria`: la IA nunca la completa (solo hay fotos de stock); si vino, se saca.
    - `diseno`: se sacan las claves/valores fuera de los enums del schema (la
      plantilla usa el default del rubro); `tema` se valida contra `TEMAS`. Si queda
      vacío, se saca entero."""
    props = schema.get("properties") or {}
    dropped: list[str] = []
    # 7.I1: `instagram` lo inyecta el builder desde el lead, nunca el modelo.
    if "instagram" in content:
        del content["instagram"]
        dropped.append("instagram")
    textos = content.get("textos")
    if isinstance(textos, dict) and isinstance(textos.get("frase"), str):
        frase = textos["frase"]
        if len(frase) > FRASE_MAX:
            textos["frase"] = frase[:FRASE_MAX].rstrip()
            dropped.append("textos.frase(recortada)")
    if "galeria" in props and "galeria" in content:
        del content["galeria"]
        dropped.append("galeria")
    if "diseno" in props and "diseno" in content:
        diseno = content["diseno"]
        if not isinstance(diseno, dict):
            del content["diseno"]
            return dropped + ["diseno"]
        allowed = _resolve(props["diseno"], schema).get("properties") or {}
        for key in list(diseno):
            if key == "tema":  # enum fijo propio, aunque el schema todavía no lo declare
                enum = TEMAS
            else:
                enum = _resolve(allowed.get(key, {}), schema).get("enum")
            if enum is None or diseno[key] not in enum:
                del diseno[key]
                dropped.append(f"diseno.{key}")
        if not diseno:
            del content["diseno"]
    return dropped


# --- campos requeridos faltantes ---------------------------------------------------


def _resolve(node: dict[str, Any], root: dict[str, Any]) -> dict[str, Any]:
    seen = 0
    while isinstance(node, dict) and "$ref" in node and seen < 20:
        ref = node["$ref"]
        if not ref.startswith("#/"):
            return {}
        target: Any = root
        for part in ref[2:].split("/"):
            target = target.get(part, {}) if isinstance(target, dict) else {}
        node = {**target, **{k: v for k, v in node.items() if k != "$ref"}}
        seen += 1
    return node if isinstance(node, dict) else {}


_MISSING = object()


def skeleton(node: dict[str, Any], root: dict[str, Any]) -> Any:
    """Valor mínimo que cumple `node`, con `"[COMPLETAR]"` en los textos. `_MISSING`
    si no hay uno obvio (el campo se deja afuera y lo marca la validación)."""
    node = _resolve(node, root)
    if "const" in node:
        return node["const"]
    for key in ("anyOf", "oneOf"):
        if key in node:
            base = {k: v for k, v in node.items() if k != key}
            # una opción sin `type` es una restricción sobre el mismo nodo
            # (ej. `anyOf: [{required: [whatsapp]}, ...]`): se combina con él
            options = []
            for opt in node[key]:
                opt = _resolve(opt, root)
                constraint = base and "type" not in opt and "const" not in opt
                options.append({**base, **opt} if constraint else opt)
            for opt in options:  # preferir la opción "[COMPLETAR]"
                if opt.get("const") == COMPLETAR:
                    return COMPLETAR
            values = [v for v in (skeleton(opt, root) for opt in options) if v is not _MISSING]
            # preferir la opción que deja algo marcado para Ulises (ej. agenda con
            # franjas "[COMPLETAR]" antes que afirmar `toma_turnos: false`)
            for value in values:
                if _has_completar(value):
                    return value
            return values[0] if values else _MISSING
    kind = node.get("type")
    if kind == "string":
        return COMPLETAR
    if kind == "object":
        out = {}
        for name in node.get("required", []):
            value = skeleton((node.get("properties") or {}).get(name, {}), root)
            if value is _MISSING:
                return _MISSING
            out[name] = value
        return out
    if kind == "array":
        n = int(node.get("minItems", 0))
        item = skeleton(node.get("items") or {}, root) if n else None
        return _MISSING if item is _MISSING else [copy.deepcopy(item) for _ in range(n)]
    if kind == "integer" or kind == "number":
        return node.get("minimum", 0)
    if kind == "boolean":
        return False
    return _MISSING


def fill_missing_required(
    content: dict[str, Any], schema: dict[str, Any], _node: dict[str, Any] | None = None, _path: str = ""
) -> list[str]:
    """Completa (in place) los campos requeridos que faltan, recorriendo objetos
    anidados. Devuelve las rutas completadas."""
    node = _resolve(schema if _node is None else _node, schema)
    props = node.get("properties") or {}
    filled: list[str] = []
    for name in node.get("required", []):
        path = f"{_path}.{name}".lstrip(".")
        if name not in content:
            value = skeleton(props.get(name, {}), schema)
            if value is not _MISSING:
                content[name] = value
                filled.append(path)
    for name, value in content.items():
        sub = _resolve(props.get(name, {}), schema)
        path = f"{_path}.{name}".lstrip(".")
        if isinstance(value, dict) and sub.get("type") == "object":
            filled += fill_missing_required(value, schema, sub, path)
        elif isinstance(value, list) and sub.get("type") == "array":
            items = _resolve(sub.get("items") or {}, schema)
            if items.get("type") == "object":
                for i, item in enumerate(value):
                    if isinstance(item, dict):
                        filled += fill_missing_required(item, schema, items, f"{path}[{i}]")
    return filled


def _admits(value: Any, sub: dict[str, Any], root: dict[str, Any]) -> bool:
    doc = {**sub, "definitions": root.get("definitions", {})}
    return jsonschema.Draft7Validator(doc).is_valid(value)


def _has_completar(value: Any) -> bool:
    if isinstance(value, str):
        return value == COMPLETAR
    if isinstance(value, dict):
        return any(_has_completar(v) for v in value.values())
    if isinstance(value, list):
        return any(_has_completar(v) for v in value)
    return False


def drop_invalid_completar(
    content: dict[str, Any], schema: dict[str, Any], _node: dict[str, Any] | None = None, _path: str = ""
) -> list[str]:
    """Saca (in place) los campos **opcionales** con `"[COMPLETAR]"` que el schema no
    admite (ej. `servicios[].precio`, `saludo` o `voz` del recepcionista: si no se
    saben, se omiten). Devuelve las rutas sacadas."""
    node = _resolve(schema if _node is None else _node, schema)
    props = node.get("properties") or {}
    required = set(node.get("required", []))
    dropped: list[str] = []
    for name in list(content):
        value = content[name]
        sub = props.get(name)
        if sub is None:
            continue
        path = f"{_path}.{name}".lstrip(".")
        if name not in required and _has_completar(value) and not _admits(value, sub, schema):
            del content[name]
            dropped.append(path)
            continue
        sub = _resolve(sub, schema)
        if isinstance(value, dict) and sub.get("type") == "object":
            dropped += drop_invalid_completar(value, schema, sub, path)
        elif isinstance(value, list) and sub.get("type") == "array":
            items = _resolve(sub.get("items") or {}, schema)
            if items.get("type") == "object":
                for i, item in enumerate(value):
                    if isinstance(item, dict):
                        dropped += drop_invalid_completar(item, schema, items, f"{path}[{i}]")
    return dropped


def postprocess(
    content: dict[str, Any], lead_context: dict[str, Any], schema: dict[str, Any]
) -> dict[str, Any]:
    """`sanitize` + `fill_missing_required` (solo si vino un objeto no vacío)."""
    if not content:
        return content
    content, removed = sanitize(content, lead_context, schema)
    if removed:
        logger.warning("generate_content: se sacó contenido inventado: %s", ", ".join(removed))
    unusable = drop_unusable_landing_fields(content, schema)
    if unusable:
        logger.warning("generate_content: se sacó lo que la IA no puede decidir: %s", ", ".join(unusable))
    dropped = drop_invalid_completar(content, schema)
    if dropped:
        logger.info("generate_content: opcionales sin dato que no admiten [COMPLETAR]: %s", ", ".join(dropped))
    filled = fill_missing_required(content, schema)
    if filled:
        logger.info("generate_content: campos requeridos faltantes -> [COMPLETAR]: %s", ", ".join(filled))
    return content
