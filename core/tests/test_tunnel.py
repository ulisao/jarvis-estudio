"""0.4: /healthz, bloqueo de /admin por el túnel y derivación del host público."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from core.settings.base import public_origin

ROOT = Path(__file__).resolve().parent.parent.parent


def test_healthz_200_json_sin_auth_ni_db(client):
    # Sin marca django_db: si la vista tocara la DB, pytest-django fallaría.
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_healthz_por_el_tunel(client):
    resp = client.get("/healthz", HTTP_CF_RAY="abc123-EZE", HTTP_CF_CONNECTING_IP="1.2.3.4")
    assert resp.status_code == 200


def test_healthz_solo_get(client):
    assert client.post("/healthz").status_code == 405


@pytest.mark.django_db
@pytest.mark.parametrize("header", ["HTTP_CF_RAY", "HTTP_CF_CONNECTING_IP"])
def test_admin_por_el_tunel_da_404(client, header):
    assert client.get("/admin/login/", **{header: "x"}).status_code == 404


@pytest.mark.django_db
def test_admin_por_el_tunel_con_flag(client, settings):
    settings.ADMIN_VIA_TUNNEL = True
    assert client.get("/admin/login/", HTTP_CF_RAY="x").status_code == 200


@pytest.mark.django_db
def test_admin_local_sigue_andando(client):
    assert client.get("/admin/login/").status_code == 200


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://jarvis.ejemplo.com", ("jarvis.ejemplo.com", "https://jarvis.ejemplo.com")),
        ("https://jarvis.ejemplo.com/tg/", ("jarvis.ejemplo.com", "https://jarvis.ejemplo.com")),
        ("http://localhost:8000", ("localhost", "http://localhost:8000")),
        ("", (None, None)),
        ("jarvis.ejemplo.com", (None, None)),
    ],
)
def test_public_origin(url, expected):
    assert public_origin(url) == expected


@pytest.mark.parametrize("module", ["core.settings.prod", "core.settings.dev"])
def test_host_publico_en_allowed_hosts_y_csrf(module):
    # Proceso aparte: los settings se evalúan al importar.
    code = (
        f"import json, {module} as s; "
        "print(json.dumps([s.ALLOWED_HOSTS, s.CSRF_TRUSTED_ORIGINS]))"
    )
    env = {
        **os.environ,
        "PUBLIC_BASE_URL": "https://jarvis.ejemplo.com/",
        "DJANGO_ALLOWED_HOSTS": "localhost",
        "DJANGO_SECRET_KEY": "x",
    }
    out = subprocess.run(
        [sys.executable, "-c", code], env=env, cwd=ROOT, capture_output=True, text=True, check=True
    )
    hosts, csrf = json.loads(out.stdout.strip().splitlines()[-1])
    assert hosts == ["localhost", "jarvis.ejemplo.com"]
    assert csrf == ["https://jarvis.ejemplo.com"]


def test_compose_tiene_cloudflared_con_profile():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    svc = compose["services"]["cloudflared"]
    assert svc["image"].startswith("cloudflare/cloudflared:")
    assert not svc["image"].endswith(":latest")
    assert "--no-autoupdate" in svc["command"]
    assert svc["environment"]["TUNNEL_TOKEN"].startswith("${CLOUDFLARE_TUNNEL_TOKEN")
    assert svc["profiles"] == ["tunnel"]
    assert "ports" not in svc
