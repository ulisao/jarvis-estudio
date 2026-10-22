"""`WorkPlanWriter` sobre Notion (base "Planes"). Stub de 9.0; 9.P1 lo implementa."""

from __future__ import annotations

from typing import Any


class NotionWorkPlanWriter:
    def publish(self, titulo: str, markdown: str, *, propiedades: dict[str, Any] | None = None) -> str:
        raise NotImplementedError("NotionWorkPlanWriter.publish: pendiente de 9.P1")
