"""Cliente del servicio de render (Remotion, 12.R1): `POST {MARKETING_RENDER_URL}/render`."""

from __future__ import annotations

from typing import Any

import httpx
from django.conf import settings

from core.contracts import RenderError


class HttpPiezaRenderer:
    def render(self, guion: dict[str, Any], destino: str) -> list[str]:
        url = f"{str(settings.MARKETING_RENDER_URL).rstrip('/')}/render"
        timeout = float(settings.MARKETING_RENDER_TIMEOUT_S)
        try:
            resp = httpx.post(url, json={"guion": guion, "destino": destino}, timeout=timeout)
        except httpx.TimeoutException as exc:
            raise RenderError(f"el servicio de render no respondió en {timeout:g} s") from exc
        except httpx.HTTPError as exc:
            raise RenderError(f"no se pudo conectar con el servicio de render ({url}): {exc}") from exc
        if resp.status_code != 200:
            raise RenderError(f"el servicio de render respondió {resp.status_code}: {_detalle(resp)}")
        try:
            archivos = resp.json()["archivos"]
        except (ValueError, KeyError, TypeError) as exc:
            raise RenderError("respuesta inválida del servicio de render (falta 'archivos')") from exc
        if not isinstance(archivos, list) or not all(isinstance(a, str) for a in archivos):
            raise RenderError("respuesta inválida del servicio de render ('archivos' no es una lista de rutas)")
        return list(archivos)


def _detalle(resp: httpx.Response) -> str:
    try:
        data = resp.json()
    except ValueError:
        return resp.text[:300]
    errores = data.get("errores") if isinstance(data, dict) else None
    if errores:
        return "; ".join(str(e) for e in errores)[:500]
    if isinstance(data, dict) and data.get("error"):
        return str(data["error"])[:500]
    return str(data)[:300]
