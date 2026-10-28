"""Compilación de una plantilla copiada en `builds/<lead>-<fecha>/` (3.F4).

La imagen de `web`/`worker` es Python sin Node. Dos caminos:

- **Servicio `builder`** (`apps/factory/compose.builder.yml`, imagen `node:22-slim`,
  incluido desde `docker-compose.yml`): el worker le hace `POST /build` con
  `{"kind", "dir"}`; `builder` monta el mismo repo en `/app`, así la carpeta del
  build es la misma ruta en los dos contenedores. Es el camino por defecto dentro
  de Docker.
- **npm local** (subprocess): si hay `npm` en el PATH y no se configuró
  `FACTORY_BUILDER_URL` (por ejemplo, corriendo en el host).

En tests la compilación se inyecta (`TemplateServiceBuilder(compile_fn=...)`).
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import httpx
from django.conf import settings

from core.contracts.types import ServiceKind

DEFAULT_BUILDER_URL = "http://builder:8787"
COMPILE_TIMEOUT_S = 900

# script de npm y salida (relativa a la carpeta del build) por plantilla
SCRIPTS = {
    ServiceKind.LANDING: ("build", "out"),
    ServiceKind.BOT_WHATSAPP: ("render", "dist/flow.json"),
    ServiceKind.RECEPCIONISTA: ("render", "dist/assistant.json"),
}


class BuildError(Exception):
    """La plantilla no compiló (el mensaje trae el final del log)."""


def output_path(kind: ServiceKind, build_dir: Path) -> Path:
    return Path(build_dir) / SCRIPTS[ServiceKind(kind)][1]


def _checked_output(kind: ServiceKind, build_dir: Path, log: str = "") -> Path:
    out = output_path(kind, build_dir)
    if not out.exists():
        raise BuildError(f"la compilación no generó {out.name}\n{log[-2000:]}")
    return out


def compile_local(kind: ServiceKind, build_dir: Path) -> Path:
    """`npm ci` + `npm run <script>` en `build_dir` con el npm del sistema."""
    script, _ = SCRIPTS[ServiceKind(kind)]
    env = {**os.environ, "NEXT_TELEMETRY_DISABLED": "1"}
    env.pop("CONTENT_PATH", None)  # se usa el content.json de la carpeta
    log = ""
    for cmd in (["npm", "ci", "--no-audit", "--no-fund", "--prefer-offline"], ["npm", "run", script]):
        try:
            proc = subprocess.run(
                cmd, cwd=build_dir, env=env, capture_output=True, text=True, timeout=COMPILE_TIMEOUT_S
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise BuildError(f"{' '.join(cmd)}: {exc}") from exc
        log += proc.stdout + proc.stderr
        if proc.returncode != 0:
            raise BuildError(f"{' '.join(cmd)} salió con {proc.returncode}\n{log[-2000:]}")
    return _checked_output(kind, build_dir, log)


def compile_remote(kind: ServiceKind, build_dir: Path, url: str) -> Path:
    """Le pide al servicio `builder` que compile `build_dir` (misma ruta en los dos contenedores).
    Manda `BUILDER_TOKEN` en `X-Builder-Token`: el builder corre `npm` y no atiende a cualquiera."""
    token = getattr(settings, "BUILDER_TOKEN", "")
    if not token:
        raise BuildError("falta BUILDER_TOKEN en .env (el mismo valor que usa el servicio builder)")
    try:
        resp = httpx.post(
            f"{url.rstrip('/')}/build",
            json={"kind": ServiceKind(kind).value, "dir": str(build_dir)},
            headers={"X-Builder-Token": token},
            timeout=COMPILE_TIMEOUT_S,
        )
    except httpx.HTTPError as exc:
        raise BuildError(
            f"no se pudo hablar con el builder en {url} ({exc}); ¿está levantado el servicio `builder`?"
        ) from exc
    try:
        body = resp.json()
    except ValueError:
        body = {"ok": False, "log": resp.text}
    if resp.status_code != 200 or not body.get("ok"):
        raise BuildError(f"el builder devolvió HTTP {resp.status_code}\n{str(body.get('log', ''))[-2000:]}")
    return _checked_output(kind, build_dir, str(body.get("log", "")))


def default_compile(kind: ServiceKind, build_dir: Path) -> Path:
    url = getattr(settings, "FACTORY_BUILDER_URL", "") or os.environ.get("FACTORY_BUILDER_URL", "")
    if not url and shutil.which("npm"):
        return compile_local(kind, build_dir)
    return compile_remote(kind, build_dir, url or DEFAULT_BUILDER_URL)
