"""Chequeos de configuración (`manage.py check`; los `deploy` con `check --deploy`).

Los avisos comunes salen también al arrancar `web` (el `migrate` corre los chequeos); un Error
común frenaría el arranque, por eso los que pueden tirar el servidor son de `deploy`.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from django.conf import settings
from django.core.checks import Error, Warning, register


@register()
def check_admin_hosts(app_configs, **kwargs):
    if getattr(settings, "ADMIN_VIA_TUNNEL", False) and not getattr(settings, "ADMIN_HOSTS", []):
        return [
            Warning(
                "ADMIN_VIA_TUNNEL=true ya no abre /admin ni /panel por el túnel.",
                hint="Poné en ADMIN_HOSTS el hostname protegido con Cloudflare Access "
                "(ej.: ADMIN_HOSTS=jarvis-admin.friese.com.ar).",
                id="jarvis.W001",
            )
        ]
    return []


# --- R1: con el backend `db`, los links "Plan listo" van al panel ------------------------------


def _panel_en_host_publico() -> bool:
    """El panel (`/panel`) por el host público da 404 (solo se sirve en ADMIN_HOSTS)."""
    if getattr(settings, "PERSONAL_BACKEND", "notion") != "db":
        return False
    panel = urlsplit(getattr(settings, "PANEL_BASE_URL", "") or "").hostname
    public = urlsplit(getattr(settings, "PUBLIC_BASE_URL", "") or "").hostname
    return bool(panel) and panel == public


_PANEL_MSG = "PANEL_BASE_URL es el host público del túnel: los links del panel (\"Plan listo\") dan 404."
_PANEL_HINT = (
    "Poné PANEL_BASE_URL=https://jarvis-admin.friese.com.ar (el hostname con Cloudflare Access, "
    "que también va en ADMIN_HOSTS)."
)


@register()
def check_panel_base_url(app_configs, **kwargs):
    return [Warning(_PANEL_MSG, hint=_PANEL_HINT, id="jarvis.W002")] if _panel_en_host_publico() else []


@register(deploy=True)
def check_panel_base_url_deploy(app_configs, **kwargs):
    return [Error(_PANEL_MSG, hint=_PANEL_HINT, id="jarvis.E001")] if _panel_en_host_publico() else []


# --- R7: la web del estudio necesita CORS para mandar consultas ---------------------------------


@register(deploy=True)
def check_consultas_origins(app_configs, **kwargs):
    if getattr(settings, "CONSULTAS_ORIGINS", []):
        return []
    return [
        Warning(
            "CONSULTAS_ORIGINS está vacío: la web del estudio no puede mandar consultas (el chat cae a WhatsApp).",
            hint="Poné CONSULTAS_ORIGINS=https://estudiobaretta.com.ar,https://www.estudiobaretta.com.ar en .env.",
            id="jarvis.W003",
        )
    ]
