"""Config del asistente de Vapi como código (2.V1).

`assistant.json` tiene placeholders `${NOMBRE}` que se resuelven al sincronizar:

- `${PUBLIC_BASE_URL}`     → `settings.PUBLIC_BASE_URL` (sin `/` final)
- `${VAPI_WEBHOOK_SECRET}` → `settings.VAPI_WEBHOOK_SECRET` (si está vacío se sacan los
  `headers` que lo usan)
- `${SYSTEM_PROMPT}`       → contenido de `prompts/assistant_system.md`
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from django.conf import settings

BASE_DIR = Path(__file__).resolve().parent
ASSISTANT_PATH = BASE_DIR / "assistant.json"
SYSTEM_PROMPT_PATH = BASE_DIR / "prompts" / "assistant_system.md"
SECRET_HEADER = "X-Vapi-Secret"

_PLACEHOLDER = re.compile(r"\$\{([A-Z_]+)\}")


class AssistantConfigError(ValueError):
    pass


def load_raw(path: Path = ASSISTANT_PATH) -> dict[str, Any]:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def system_prompt(path: Path = SYSTEM_PROMPT_PATH) -> str:
    return path.read_text(encoding="utf-8").strip()


def placeholder_values() -> dict[str, str]:
    return {
        "PUBLIC_BASE_URL": (settings.PUBLIC_BASE_URL or "").rstrip("/"),
        "VAPI_WEBHOOK_SECRET": settings.VAPI_WEBHOOK_SECRET or "",
        "SYSTEM_PROMPT": system_prompt(),
    }


def _resolve(node: Any, values: dict[str, str]) -> Any:
    if isinstance(node, dict):
        return {k: _resolve(v, values) for k, v in node.items()}
    if isinstance(node, list):
        return [_resolve(v, values) for v in node]
    if isinstance(node, str):

        def sub(match: re.Match) -> str:
            name = match.group(1)
            if name not in values:
                raise AssistantConfigError(f"Placeholder desconocido en assistant.json: ${{{name}}}")
            return values[name]

        return _PLACEHOLDER.sub(sub, node)
    return node


def _drop_empty_secret_headers(node: Any) -> None:
    """Saca `headers` con el secreto vacío (Vapi rechazaría o mandaría un header vacío)."""
    if isinstance(node, dict):
        headers = node.get("headers")
        if isinstance(headers, dict) and SECRET_HEADER in headers and not headers[SECRET_HEADER]:
            headers.pop(SECRET_HEADER)
            if not headers:
                node.pop("headers")
        for v in node.values():
            _drop_empty_secret_headers(v)
    elif isinstance(node, list):
        for v in node:
            _drop_empty_secret_headers(v)


def build_config(raw: dict[str, Any] | None = None) -> dict[str, Any]:
    """Config lista para mandar a la API (placeholders resueltos)."""
    raw = copy.deepcopy(raw if raw is not None else load_raw())
    config = _resolve(raw, placeholder_values())
    _drop_empty_secret_headers(config)
    return config


def config_hash(config: dict[str, Any]) -> str:
    blob = json.dumps(config, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def masked(config: dict[str, Any]) -> dict[str, Any]:
    """Copia para imprimir: el secreto del webhook se tapa."""
    out = copy.deepcopy(config)

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            headers = node.get("headers")
            if isinstance(headers, dict) and headers.get(SECRET_HEADER):
                headers[SECRET_HEADER] = "***"
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(out)
    return out
