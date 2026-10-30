"""Cliente del servicio de render (Remotion). Stub de 12.0: 12.R1 lo implementa."""

from __future__ import annotations

from typing import Any

from core.contracts import RenderError


class HttpPiezaRenderer:
    def render(self, guion: dict[str, Any], destino: str) -> list[str]:
        raise RenderError("render service not implemented yet")
