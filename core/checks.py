"""Chequeos de configuración (`manage.py check`; los `deploy` con `check --deploy`)."""

from __future__ import annotations

from django.conf import settings
from django.core.checks import Warning, register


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
