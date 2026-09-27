"""Cliente mínimo de la API de Vapi (solo assistants). Crear/editar un asistente no cuesta."""

from __future__ import annotations

from typing import Any

import httpx
from django.conf import settings

VAPI_API = "https://api.vapi.ai"


class VapiError(Exception):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class VapiClient:
    def __init__(self, private_key: str | None = None, *, timeout: float = 20.0):
        key = private_key if private_key is not None else settings.VAPI_PRIVATE_KEY
        if not key:
            raise VapiError("Falta VAPI_PRIVATE_KEY en .env")
        self._http = httpx.Client(
            base_url=VAPI_API,
            headers={"Authorization": f"Bearer {key}"},
            timeout=timeout,
        )

    def _request(self, method: str, path: str, **kwargs) -> Any:
        try:
            resp = self._http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise VapiError(f"{method} {path}: {exc}") from None
        if resp.status_code >= 400:
            raise VapiError(f"{method} {path} → {resp.status_code}: {resp.text[:500]}", resp.status_code)
        return resp.json() if resp.content else None

    def list_assistants(self) -> list[dict[str, Any]]:
        data = self._request("GET", "/assistant", params={"limit": 1000})
        return data if isinstance(data, list) else []

    def find_by_name(self, name: str) -> dict[str, Any] | None:
        for item in self.list_assistants():
            if item.get("name") == name:
                return item
        return None

    def create_assistant(self, config: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/assistant", json=config)

    def update_assistant(self, assistant_id: str, config: dict[str, Any]) -> dict[str, Any]:
        return self._request("PATCH", f"/assistant/{assistant_id}", json=config)

    def close(self) -> None:
        self._http.close()
