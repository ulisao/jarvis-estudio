from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401,F403
from .base import PUBLIC_BASE_URL, env_bool, env_or, with_public_host

DEBUG = env_bool("DJANGO_DEBUG", True)
SECRET_KEY = env_or("DJANGO_SECRET_KEY", "dev-insecure-no-usar-en-prod")
ALLOWED_HOSTS = with_public_host(
    [h.strip() for h in env_or("DJANGO_ALLOWED_HOSTS", "*").split(",") if h.strip()]
)

# dev (DEBUG, clave pública, ALLOWED_HOSTS="*") nunca detrás del túnel: es el default de compose,
# así que un `.env` de servidor sin DJANGO_SETTINGS_MODULE quedaría expuesto a internet.
if (env_or("CLOUDFLARE_TUNNEL_TOKEN", "") or PUBLIC_BASE_URL.startswith("https://")) and not env_bool(
    "ALLOW_DEV_WITH_TUNNEL", False
):
    raise ImproperlyConfigured(
        "core.settings.dev con el túnel (CLOUDFLARE_TUNNEL_TOKEN o PUBLIC_BASE_URL https): en el "
        "servidor poné DJANGO_SETTINGS_MODULE=core.settings.prod en .env; para probar en la PC, "
        "ALLOW_DEV_WITH_TUNNEL=true."
    )
