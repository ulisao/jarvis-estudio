"""Cliente mínimo de Cloudflare Pages (Direct Upload por API) para los previews (3.F4).

Flujo (el mismo que usa `wrangler pages deploy`):

1. `GET  /accounts/{acc}/pages/projects/{name}` → si 404, `POST /accounts/{acc}/pages/projects`
2. `GET  /accounts/{acc}/pages/projects/{name}/upload-token` → JWT para los assets
3. `POST /pages/assets/check-missing` (Bearer JWT) con los hashes → cuáles faltan
4. `POST /pages/assets/upload` (Bearer JWT) con los que faltan, en base64
5. `POST /pages/assets/upsert-hashes` (Bearer JWT) con todos los hashes
6. `POST /accounts/{acc}/pages/projects/{name}/deployments` (multipart: `manifest`
   `{"/ruta": hash}` + `_headers` como archivo) → `result.url`

**A verificar en la corrida real**: wrangler calcula el hash con blake3
(`blake3(base64(contenido) + extensión)[:32]`); acá usamos sha256 con la misma
entrada (blake3 no está en `requirements.txt`). El hash es la clave del asset; si
Cloudflare lo recalculara y rechazara, hay que cambiar `asset_hash`.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import mimetypes
from pathlib import Path
from typing import Any

import httpx

log = logging.getLogger(__name__)

API = "https://api.cloudflare.com/client/v4"
PREVIEW_PREFIX = "jv-"  # `builder.project_name`: los únicos proyectos que se pueden borrar
# Archivos de configuración de Pages: van como campos del deployment, no como assets.
SPECIAL_FILES = ("_headers", "_redirects", "_routes.json")
UPLOAD_BATCH_FILES = 50
UPLOAD_BATCH_BYTES = 20 * 1024 * 1024
# Tipos que `mimetypes` no siempre conoce según el sistema (fotos WebP y fuentes de la plantilla landing).
CONTENT_TYPES = {".webp": "image/webp", ".woff2": "font/woff2", ".svg": "image/svg+xml", ".avif": "image/avif"}


def content_type(name: str) -> str:
    ext = Path(name).suffix.lower()
    return CONTENT_TYPES.get(ext) or mimetypes.guess_type(name)[0] or "application/octet-stream"


class PagesError(Exception):
    """Error del API de Cloudflare Pages (mensaje entendible)."""


def asset_hash(data: bytes, extension: str) -> str:
    return hashlib.sha256(base64.b64encode(data) + extension.encode()).hexdigest()[:32]


def collect_assets(directory: Path) -> dict[str, tuple[str, Path]]:
    """`{"/ruta": (hash, archivo)}` de todo lo que hay en `directory` (sin los especiales)."""
    assets: dict[str, tuple[str, Path]] = {}
    for file in sorted(p for p in directory.rglob("*") if p.is_file()):
        rel = file.relative_to(directory).as_posix()
        if rel in SPECIAL_FILES:
            continue
        assets["/" + rel] = (asset_hash(file.read_bytes(), file.suffix.lstrip(".")), file)
    return assets


class PagesClient:
    def __init__(self, token: str, account_id: str, *, timeout: float = 60.0) -> None:
        if not token or not account_id:
            raise PagesError("faltan CLOUDFLARE_API_TOKEN o CLOUDFLARE_ACCOUNT_ID")
        self.account_id = account_id
        self._http = httpx.Client(
            base_url=API, timeout=timeout, headers={"Authorization": f"Bearer {token}"}
        )

    def close(self) -> None:
        self._http.close()

    # --- helpers --------------------------------------------------------------

    def _projects(self, name: str = "") -> str:
        base = f"/accounts/{self.account_id}/pages/projects"
        return f"{base}/{name}" if name else base

    @staticmethod
    def _result(resp: httpx.Response, what: str) -> Any:
        try:
            body = resp.json()
        except ValueError:
            body = {}
        if resp.status_code >= 400 or not body.get("success", False):
            errors = body.get("errors") or [{"message": resp.text[:300]}]
            msg = "; ".join(f"{e.get('code', '')} {e.get('message', '')}".strip() for e in errors)
            raise PagesError(f"Cloudflare Pages: {what} falló (HTTP {resp.status_code}): {msg}")
        return body.get("result")

    # --- API ------------------------------------------------------------------

    def ensure_project(self, name: str) -> dict[str, Any]:
        resp = self._http.get(self._projects(name))
        if resp.status_code == 404:
            resp = self._http.post(self._projects(), json={"name": name, "production_branch": "main"})
            return self._result(resp, f"crear el proyecto {name}")
        return self._result(resp, f"leer el proyecto {name}")

    def deploy(self, name: str, directory: Path) -> dict[str, Any]:
        """Sube `directory` como deployment de `name`. Devuelve el `result` (con `url`)."""
        directory = Path(directory)
        assets = collect_assets(directory)
        if not assets:
            raise PagesError(f"no hay archivos para subir en {directory}")
        jwt = self._result(self._http.get(f"{self._projects(name)}/upload-token"), "pedir upload-token")["jwt"]
        auth = {"Authorization": f"Bearer {jwt}"}
        hashes = sorted({h for h, _ in assets.values()})

        missing = self._result(
            self._http.post("/pages/assets/check-missing", json={"hashes": hashes}, headers=auth),
            "check-missing",
        ) or []
        by_hash = {h: f for h, f in assets.values()}
        batch: list[dict[str, Any]] = []
        size = 0
        for h in missing:
            file = by_hash[h]
            data = base64.b64encode(file.read_bytes()).decode()
            ctype = content_type(file.name)
            batch.append({"key": h, "value": data, "metadata": {"contentType": ctype}, "base64": True})
            size += len(data)
            if len(batch) >= UPLOAD_BATCH_FILES or size >= UPLOAD_BATCH_BYTES:
                self._result(self._http.post("/pages/assets/upload", json=batch, headers=auth), "subir assets")
                batch, size = [], 0
        if batch:
            self._result(self._http.post("/pages/assets/upload", json=batch, headers=auth), "subir assets")
        self._result(
            self._http.post("/pages/assets/upsert-hashes", json={"hashes": hashes}, headers=auth),
            "upsert-hashes",
        )

        manifest = {path: h for path, (h, _) in assets.items()}
        # Multipart siempre (como wrangler): `manifest` como campo sin nombre de archivo.
        files: list[tuple[str, tuple[str | None, bytes]]] = [("manifest", (None, json.dumps(manifest).encode()))]
        files += [
            (special, (special, (directory / special).read_bytes()))
            for special in SPECIAL_FILES
            if (directory / special).is_file()
        ]
        resp = self._http.post(f"{self._projects(name)}/deployments", files=files)
        return self._result(resp, f"crear el deployment de {name}")

    def delete_project(self, name: str) -> bool:
        """Borra el proyecto (con sus deployments). `False` si ya no existía. Solo previews
        (`jv-...`): el token puede borrar cualquier proyecto de la cuenta, como la web del estudio."""
        if not name.startswith(PREVIEW_PREFIX):
            raise PagesError(f"no borro {name!r}: solo proyectos de previews ({PREVIEW_PREFIX}...)")
        resp = self._http.delete(self._projects(name))
        if resp.status_code == 404:
            return False
        self._result(resp, f"borrar el proyecto {name}")
        return True
