from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401,F403
from .base import DATABASES, GOOGLE_OAUTH_CLIENT_ID, GOOGLE_TOKEN_KEY, REDIS_URL, SECRET_KEY, env_bool

DEBUG = env_bool("DJANGO_DEBUG", False)
DEV_PASSWORD = "jarvis"  # la de desarrollo de Postgres y Redis (defaults de compose)

if not SECRET_KEY:
    raise ImproperlyConfigured("DJANGO_SECRET_KEY es obligatorio en producción")
if DATABASES["default"].get("PASSWORD") in ("", DEV_PASSWORD):
    raise ImproperlyConfigured(
        "Postgres usa la contraseña de desarrollo: poné POSTGRES_PASSWORD en .env y cambiala también en "
        "la base (ALTER USER jarvis PASSWORD '...'; ver PENDIENTES_ULISES.md)."
    )
if (urlsplit(REDIS_URL).password or "") in ("", DEV_PASSWORD):
    raise ImproperlyConfigured(
        "Redis sin contraseña o con la de desarrollo: poné REDIS_PASSWORD en .env (y sacá REDIS_URL si la tenés)."
    )
# El token de Google se cifra con su propia clave: derivarlo de SECRET_KEY ataba las dos (rotar
# una rompía la otra y filtrar una filtraba las dos). Para conservar un token ya autorizado,
# GOOGLE_TOKEN_KEY puede tomar el valor actual de DJANGO_SECRET_KEY (misma clave derivada).
if GOOGLE_OAUTH_CLIENT_ID and not GOOGLE_TOKEN_KEY:
    raise ImproperlyConfigured(
        "GOOGLE_TOKEN_KEY es obligatorio en producción con Google Calendar (GOOGLE_OAUTH_CLIENT_ID): "
        "poné un valor al azar, o el de DJANGO_SECRET_KEY si ya autorizaste Google y no querés reautorizar."
    )

# Detrás de Cloudflare Tunnel: el TLS termina en Cloudflare.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_AGE = 12 * 60 * 60  # 12 h: sesión del admin/panel de un solo usuario

# Headers de seguridad. HSTS solo sale por HTTPS (el túnel), sin subdominios ni preload: el
# dominio es de otro proyecto y la LAN (http://127.0.0.1:8000) no se ve afectada.
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "same-origin"
