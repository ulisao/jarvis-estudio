import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CLAVES = ("MARKETING_ACTIVO", "MARKETING_TOPE_MENSUAL_USD", "MARKETING_RENDER_URL", "MARKETING_RENDER_TIMEOUT_S")


def _settings(**extra):
    code = (
        "import json, django; from django.conf import settings as s; django.setup(); "
        "print(json.dumps({'activo': s.MARKETING_ACTIVO, 'tope': s.MARKETING_TOPE_MENSUAL_USD, "
        "'url': s.MARKETING_RENDER_URL, 'timeout': s.MARKETING_RENDER_TIMEOUT_S, "
        "'apps': list(s.INSTALLED_APPS), 'ports': s.JARVIS_PORTS}))"
    )
    # Vacío (no borra): `read_env` no pisa variables existentes y vacío = default,
    # así el `.env` real no se cuela en los defaults.
    env = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "core.settings.dev",
        "DJANGO_SECRET_KEY": "x",
        "ALLOW_DEV_WITH_TUNNEL": "true",
        **{k: "" for k in CLAVES},
        **extra,
    }
    out = subprocess.run([sys.executable, "-c", code], env=env, cwd=ROOT, capture_output=True, text=True, check=True)
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_defaults():
    s = _settings()
    assert s["activo"] is False and s["tope"] == 3.0
    assert s["url"] == "http://render:3000" and s["timeout"] == 1500
    assert "apps.marketing" in s["apps"]
    assert s["ports"]["pieza_renderer"] == "apps.marketing.renderer.HttpPiezaRenderer"


def test_desde_el_entorno():
    s = _settings(
        MARKETING_ACTIVO="true",
        MARKETING_TOPE_MENSUAL_USD="1.5",
        MARKETING_RENDER_URL="http://x:1",
        MARKETING_RENDER_TIMEOUT_S="30",
    )
    assert (s["activo"], s["tope"], s["url"], s["timeout"]) == (True, 1.5, "http://x:1", 30)
