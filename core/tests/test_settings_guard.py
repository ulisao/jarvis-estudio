"""Settings: dev no corre con el túnel y prod trae los headers de seguridad (blindaje 2026-10-28).

Cada caso importa los settings en un proceso aparte (se evalúan al importar). Las variables
que importan se pisan con "" (vacío = default): `read_env` no pisa lo que ya está en el entorno,
así el `.env` real no se cuela.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent

LIMPIAS = (
    "CLOUDFLARE_TUNNEL_TOKEN", "PUBLIC_BASE_URL", "ALLOW_DEV_WITH_TUNNEL",
    "GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_TOKEN_KEY", "DJANGO_DEBUG", "DATABASE_URL", "POSTGRES_PASSWORD",
)


def importar(module: str, **extra: str) -> subprocess.CompletedProcess:
    code = (
        f"import json, {module} as s; "
        "print(json.dumps({k: getattr(s, k, None) for k in ("
        "'DEBUG', 'SECURE_HSTS_SECONDS', 'SECURE_HSTS_PRELOAD', 'SECURE_HSTS_INCLUDE_SUBDOMAINS', "
        "'SESSION_COOKIE_AGE', 'SECURE_CONTENT_TYPE_NOSNIFF', 'X_FRAME_OPTIONS', 'SECURE_REFERRER_POLICY')}))"
    )
    env = {**os.environ, "DJANGO_SECRET_KEY": "x" * 50, **{k: "" for k in LIMPIAS}, **extra}
    return subprocess.run([sys.executable, "-c", code], env=env, cwd=ROOT, capture_output=True, text=True)


def valores(proc: subprocess.CompletedProcess) -> dict:
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


# --- dev con el túnel -------------------------------------------------------------------


def test_dev_sin_tunel_anda():
    assert valores(importar("core.settings.dev", PUBLIC_BASE_URL="http://localhost:8000"))["DEBUG"] is True


@pytest.mark.parametrize(
    "extra",
    [
        {"CLOUDFLARE_TUNNEL_TOKEN": "eyJ-un-token"},
        {"PUBLIC_BASE_URL": "https://jarvis.ejemplo.com"},
    ],
)
def test_dev_no_arranca_con_el_tunel(extra):
    proc = importar("core.settings.dev", **extra)
    assert proc.returncode != 0
    assert "core.settings.prod" in proc.stderr and "ALLOW_DEV_WITH_TUNNEL" in proc.stderr


def test_dev_con_el_tunel_si_se_pide_explicito():
    proc = importar("core.settings.dev", CLOUDFLARE_TUNNEL_TOKEN="eyJ", ALLOW_DEV_WITH_TUNNEL="true")
    assert valores(proc)["DEBUG"] is True


# --- prod ---------------------------------------------------------------------------------


def test_prod_trae_los_headers_de_seguridad():
    v = valores(importar("core.settings.prod"))
    assert v["DEBUG"] is False
    assert v["SECURE_HSTS_SECONDS"] == 31536000
    assert v["SECURE_HSTS_PRELOAD"] is False and v["SECURE_HSTS_INCLUDE_SUBDOMAINS"] is False
    assert v["SESSION_COOKIE_AGE"] == 43200
    assert v["SECURE_CONTENT_TYPE_NOSNIFF"] is True
    assert v["X_FRAME_OPTIONS"] == "DENY"
    assert v["SECURE_REFERRER_POLICY"] == "same-origin"


def test_prod_con_google_calendar_exige_google_token_key():
    proc = importar("core.settings.prod", GOOGLE_OAUTH_CLIENT_ID="abc.apps.googleusercontent.com")
    assert proc.returncode != 0 and "GOOGLE_TOKEN_KEY" in proc.stderr
    ok = importar("core.settings.prod", GOOGLE_OAUTH_CLIENT_ID="abc.apps.googleusercontent.com", GOOGLE_TOKEN_KEY="k")
    assert valores(ok)["DEBUG"] is False


def test_prod_sin_google_calendar_no_pide_la_clave():
    assert valores(importar("core.settings.prod"))["DEBUG"] is False
