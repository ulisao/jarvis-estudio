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
# prod no arranca con las contraseñas de desarrollo de Postgres y Redis.
PROD_OK = {
    "DATABASE_URL": "postgres://jarvis:otra-clave@postgres:5432/jarvis",
    "REDIS_URL": "redis://:otra-clave@redis:6379/0",
}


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
def test_admin_via_tunnel_solo_ya_no_abre_el_admin(client, settings):
    # Hace falta nombrar el host (ADMIN_HOSTS): si no, cualquier hostname nuevo del túnel lo abría.
    settings.ADMIN_VIA_TUNNEL = True
    settings.ADMIN_HOSTS = []
    assert client.get("/admin/login/", HTTP_CF_RAY="x").status_code == 404


@pytest.mark.django_db
def test_admin_por_el_tunel_solo_en_admin_hosts(client, settings):
    settings.ALLOWED_HOSTS = ["jarvis.ejemplo.com", "jarvis-admin.ejemplo.com"]
    settings.ADMIN_HOSTS = ["jarvis-admin.ejemplo.com"]
    ok = client.get("/admin/login/", HTTP_CF_RAY="x", HTTP_HOST="jarvis-admin.ejemplo.com")
    assert ok.status_code == 200
    publico = client.get("/admin/login/", HTTP_CF_RAY="x", HTTP_HOST="jarvis.ejemplo.com")
    assert publico.status_code == 404
    assert client.get("/admin/login/", HTTP_CF_RAY="x", HTTP_HOST="JARVIS-ADMIN.ejemplo.com:443").status_code == 200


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
        "ADMIN_HOSTS": "",
        "ALLOW_DEV_WITH_TUNNEL": "true",  # dev con URL https: solo para leer los settings
        "GOOGLE_OAUTH_CLIENT_ID": "",
        **PROD_OK,
    }
    out = subprocess.run(
        [sys.executable, "-c", code], env=env, cwd=ROOT, capture_output=True, text=True, check=True
    )
    hosts, csrf = json.loads(out.stdout.strip().splitlines()[-1])
    assert hosts == ["localhost", "jarvis.ejemplo.com"]
    assert csrf == ["https://jarvis.ejemplo.com"]


@pytest.mark.parametrize("module", ["core.settings.prod", "core.settings.dev"])
def test_admin_hosts_entran_en_allowed_hosts_y_csrf(module):
    code = (
        f"import json, {module} as s; "
        "print(json.dumps([s.ALLOWED_HOSTS, s.CSRF_TRUSTED_ORIGINS, s.ADMIN_HOSTS]))"
    )
    env = {
        **os.environ,
        "PUBLIC_BASE_URL": "https://jarvis.ejemplo.com/",
        "DJANGO_ALLOWED_HOSTS": "localhost",
        "DJANGO_SECRET_KEY": "x",
        "ADMIN_HOSTS": " Jarvis-Admin.ejemplo.com ,",
        "ALLOW_DEV_WITH_TUNNEL": "true",
        "GOOGLE_OAUTH_CLIENT_ID": "",
        **PROD_OK,
    }
    out = subprocess.run(
        [sys.executable, "-c", code], env=env, cwd=ROOT, capture_output=True, text=True, check=True
    )
    hosts, csrf, admin = json.loads(out.stdout.strip().splitlines()[-1])
    assert admin == ["jarvis-admin.ejemplo.com"]
    assert hosts == ["localhost", "jarvis.ejemplo.com", "jarvis-admin.ejemplo.com"]
    assert csrf == ["https://jarvis.ejemplo.com", "https://jarvis-admin.ejemplo.com"]


def test_compose_tiene_cloudflared_con_profile():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    svc = compose["services"]["cloudflared"]
    assert svc["image"].startswith("cloudflare/cloudflared:")
    assert not svc["image"].endswith(":latest")
    assert "--no-autoupdate" in svc["command"]
    assert svc["environment"]["TUNNEL_TOKEN"].startswith("${CLOUDFLARE_TUNNEL_TOKEN")
    assert svc["profiles"] == ["tunnel"]
    assert "ports" not in svc


# --- 11.0: el panel cuelga del mismo bloqueo que el admin -------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("header", ["HTTP_CF_RAY", "HTTP_CF_CONNECTING_IP"])
def test_panel_por_el_tunel_da_404(client, header):
    assert client.get("/panel/", **{header: "x"}).status_code == 404


@pytest.mark.django_db
def test_panel_por_el_tunel_solo_en_admin_hosts(client, settings):
    settings.ALLOWED_HOSTS = ["jarvis.ejemplo.com", "jarvis-admin.ejemplo.com"]
    settings.ADMIN_HOSTS = ["jarvis-admin.ejemplo.com"]
    # Sin sesión staff, el panel manda al login (302): ya no es el 404 del túnel.
    assert client.get("/panel/", HTTP_CF_RAY="x", HTTP_HOST="jarvis-admin.ejemplo.com").status_code == 302
    assert client.get("/panel/", HTTP_CF_RAY="x", HTTP_HOST="jarvis.ejemplo.com").status_code == 404


@pytest.mark.django_db
def test_login_del_admin_se_frena_tras_10_fallos_por_ip(client):
    from django.core.cache import cache

    cache.clear()
    datos = {"username": "nadie", "password": "mal"}
    for _ in range(10):
        assert client.post("/admin/login/", datos, REMOTE_ADDR="9.9.9.9").status_code == 200
    assert client.post("/admin/login/", datos, REMOTE_ADDR="9.9.9.9").status_code == 429
    assert client.post("/admin/login/", datos, REMOTE_ADDR="8.8.8.8").status_code == 200  # otra IP
    assert client.get("/admin/login/", REMOTE_ADDR="9.9.9.9").status_code == 200  # solo frena el POST
    cache.clear()


def test_check_avisa_admin_via_tunnel_sin_admin_hosts(settings):
    from core.checks import check_admin_hosts

    settings.ADMIN_VIA_TUNNEL = True
    settings.ADMIN_HOSTS = []
    assert [m.id for m in check_admin_hosts(None)] == ["jarvis.W001"]
    settings.ADMIN_HOSTS = ["jarvis-admin.ejemplo.com"]
    assert check_admin_hosts(None) == []


@pytest.mark.django_db
def test_panel_local_pide_login(client):
    resp = client.get("/panel/")
    assert resp.status_code == 302
    assert "/login/" in resp["Location"]


def _settings_json(module: str, **extra_env: str) -> dict:
    code = (
        f"import json, {module} as s; "
        "print(json.dumps({'backend': s.PERSONAL_BACKEND, 'panel': s.PANEL_BASE_URL, "
        "'ports': s.JARVIS_PORTS, 'dbs': s.NOTION_IMPORT_DBS}))"
    )
    env = {**os.environ, "DJANGO_SECRET_KEY": "x", "ALLOW_DEV_WITH_TUNNEL": "true", **extra_env}
    # Vacía (no borra): `read_env` no pisa variables existentes y vacío = default,
    # así el `.env` real no se cuela en los defaults.
    for k in ("PERSONAL_BACKEND", "PANEL_BASE_URL", "NOTION_IMPORT_DBS"):
        if k not in extra_env:
            env[k] = ""
    out = subprocess.run(
        [sys.executable, "-c", code], env=env, cwd=ROOT, capture_output=True, text=True, check=True
    )
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_settings_backend_db_por_defecto():
    """Desde 2026-12 el default es la base (panel); Notion solo si se pide explícito."""
    s = _settings_json("core.settings.dev", PUBLIC_BASE_URL="https://jarvis.ejemplo.com/")
    assert s["backend"] == "db"
    assert s["panel"] == "https://jarvis.ejemplo.com"  # default = PUBLIC_BASE_URL
    assert s["ports"]["personal_context"] == "apps.estudio.adapters.DbPersonalContext"
    assert s["ports"]["work_plan_writer"] == "apps.estudio.adapters.DbWorkPlanWriter"
    assert s["dbs"]["Trabajo"] == "2172354e48f349e58f710652106318cb"
    assert set(s["dbs"]) == {
        "Trabajo", "Compromisos y agenda", "Ideas", "Proyectos personales",
        "Contactos", "Finanzas", "Planes", "Contenido",
    }


def test_settings_backend_db_apunta_los_puertos_a_estudio():
    s = _settings_json(
        "core.settings.dev", PERSONAL_BACKEND="db", PANEL_BASE_URL="https://panel.ejemplo.com/"
    )
    assert s["backend"] == "db"
    assert s["panel"] == "https://panel.ejemplo.com"
    assert s["ports"]["personal_context"] == "apps.estudio.adapters.DbPersonalContext"
    assert s["ports"]["personal_writer"] == "apps.estudio.adapters.DbPersonalContext"
    assert s["ports"]["work_plan_writer"] == "apps.estudio.adapters.DbWorkPlanWriter"
    assert s["ports"]["notifier"] == "apps.bot.notifier.PanelNotifier"  # avisos al panel (Telegram opcional)


def test_settings_backend_invalido_cae_a_db():
    assert _settings_json("core.settings.dev", PERSONAL_BACKEND="otra")["backend"] == "db"


def test_settings_backend_notion_explicito():
    s = _settings_json("core.settings.dev", PERSONAL_BACKEND="notion")
    assert s["ports"]["work_plan_writer"] == "apps.personal.notion_plan.NotionWorkPlanWriter"


def test_settings_notion_import_dbs_desde_json():
    s = _settings_json("core.settings.dev", NOTION_IMPORT_DBS='{"Ideas": "abc"}')
    assert s["dbs"] == {"Ideas": "abc"}
