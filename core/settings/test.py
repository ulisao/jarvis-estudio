"""Settings de tests: sin Postgres ni Redis, todo en memoria."""

from .base import *  # noqa: F401,F403

DEBUG = False
SECRET_KEY = "test-secret-key"
ALLOWED_HOSTS = ["*"]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
}

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_BROKER_URL = "memory://"
CELERY_RESULT_BACKEND = "cache+memory://"

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# Los tests nunca ven claves reales, aunque haya un `.env` cargado.
ANTHROPIC_API_KEY = ""
GOOGLE_PLACES_KEY = ""
TELEGRAM_BOT_TOKEN = ""
TELEGRAM_OWNER_CHAT_ID = ""
TELEGRAM_WEBHOOK_SECRET = ""
NOTION_TOKEN = ""
CLOUDFLARE_TUNNEL_TOKEN = ""
GOOGLE_OAUTH_CLIENT_ID = ""
GOOGLE_OAUTH_CLIENT_SECRET = ""
GOOGLE_TOKEN_KEY = ""
APIFY_TOKEN = ""
GOOGLE_TTS_API_KEY = ""
GEMINI_API_KEY = ""
VOZ_MOTOR = ""  # los tests que usan voz la configuran y mockean
MONTHLY_BUDGET_USD = 10.0
BUDGET_HARD_STOP_USD = 9.0

# Tests unitarios: todos los puertos usan los fakes. Un test que quiera la
# implementación real la pide con `settings.JARVIS_PORTS = {...}` o registry.override.
JARVIS_PORTS: dict[str, str] = {}

# TIME_ZONE / LANGUAGE_CODE heredados de base.
# El render falso escribe archivos vacíos: el control de calidad se prueba aparte.
MARKETING_CONTROL_CALIDAD = False
# El crítico suma llamadas al LLM falso: se prueba aparte (apps/marketing/tests/test_critico.py).
MARKETING_CRITICO_ACTIVO = False
# Los tests de leads prueban las tareas prendidas; la pausa se prueba aparte.
LEADS_ACTIVO = True
