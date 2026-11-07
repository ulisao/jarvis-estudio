"""Settings comunes. Todo lo configurable sale de variables de entorno / `.env`."""

import json
from pathlib import Path
from urllib.parse import urlsplit

import environ
from celery.schedules import crontab

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
# El `.env` es opcional: en Docker las variables llegan por el entorno.
_env_file = BASE_DIR / ".env"
if _env_file.exists():
    environ.Env.read_env(str(_env_file))


def env_or(name, default):
    """Valor crudo de la variable; si falta o está vacía (`FOO=`), el default."""
    value = env(name, default="")
    return value if value != "" else default


def env_bool(name, default):
    value = env_or(name, None)
    return default if value is None else value.strip().lower() in ("1", "true", "yes", "on")


# --- Django -----------------------------------------------------------------
SECRET_KEY = env_or("DJANGO_SECRET_KEY", "")
DEBUG = env_bool("DJANGO_DEBUG", False)
ALLOWED_HOSTS = [
    h.strip() for h in env_or("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()
]
PUBLIC_BASE_URL = env_or("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/")
# Base de las URLs del panel (`/panel/...`) que se devuelven en `Item.url` y en el aviso de planes.
PANEL_BASE_URL = env_or("PANEL_BASE_URL", PUBLIC_BASE_URL).rstrip("/")


def public_origin(url):
    """`https://jarvis.ejemplo.com/algo` -> (`jarvis.ejemplo.com`, `https://jarvis.ejemplo.com`)."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None, None
    return parts.hostname, f"{parts.scheme}://{parts.netloc}"


_public_host, _public_origin = public_origin(PUBLIC_BASE_URL)


# `/admin` y `/panel` por el túnel (headers Cf-Ray / Cf-Connecting-Ip) dan 404 salvo en estos
# hostnames (los protegidos con Cloudflare Access, ej. `jarvis-admin.<dominio>`). Vacío = 404.
ADMIN_HOSTS = [h.strip().lower() for h in env_or("ADMIN_HOSTS", "").split(",") if h.strip()]
# Viejo (true = admin por el túnel en cualquier host): solo ya no alcanza, hace falta ADMIN_HOSTS.
# Se conserva para que `manage.py check` avise (jarvis.W001).
ADMIN_VIA_TUNNEL = env_bool("ADMIN_VIA_TUNNEL", False)


def with_public_host(hosts):
    """El host público (túnel) y los ADMIN_HOSTS se aceptan siempre, aunque no estén en
    DJANGO_ALLOWED_HOSTS."""
    if "*" in hosts:
        return hosts
    for host in (_public_host, *ADMIN_HOSTS):
        if host and host not in hosts:
            hosts = [*hosts, host]
    return hosts


ALLOWED_HOSTS = with_public_host(ALLOWED_HOSTS)
CSRF_TRUSTED_ORIGINS = ([_public_origin] if _public_origin else []) + [
    f"https://{h}" for h in ADMIN_HOSTS if f"https://{h}" != _public_origin
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    # Núcleo
    "core",
    "core.costs",
    # Apps del proyecto (una por agente)
    "apps.leads",
    "apps.llm",
    "apps.bot",
    "apps.voice",
    "apps.factory",
    "apps.personal",
    "apps.consultas",
    "apps.estudio",
    "apps.panel",
    "apps.marketing",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "core.middleware.BlockAdminViaTunnelMiddleware",
    "core.middleware.AdminLoginThrottleMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "core.urls"
WSGI_APPLICATION = "core.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {
    "default": environ.Env.db_url_config(
        env_or("DATABASE_URL", "postgres://jarvis:jarvis@postgres:5432/jarvis")
    ),
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es-ar"
TIME_ZONE = "America/Argentina/Cordoba"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
# Sin collectstatic: whitenoise sirve directo desde las apps (herramienta de 1 usuario).
WHITENOISE_USE_FINDERS = True

# --- Redis / cache / Celery ---------------------------------------------------
# Redis pide contraseña (REDIS_PASSWORD en compose; "jarvis" en desarrollo, prod no la acepta).
# La cache de Django guarda con pickle: vale porque Redis está en la red interna y autenticado.
REDIS_URL = env_or("REDIS_URL", "redis://:jarvis@redis:6379/0")

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
    }
}

CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_ALWAYS_EAGER = False
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
# Ninguna tarea cuelga un worker (son 2): a los 300 s salta SoftTimeLimitExceeded (las tareas
# lo atrapan como cualquier error y avisan) y a los 360 s se mata. Las largas tienen su propio
# límite en el decorador (procesar_consulta, prospect_weekly, analyze_instagram, enriquecer_instagram,
# Fábrica).
CELERY_TASK_SOFT_TIME_LIMIT = 300
CELERY_TASK_TIME_LIMIT = 360
# Ningún código de producción hace `.get()` de una tarea: no se guardan resultados en Redis.
CELERY_TASK_IGNORE_RESULT = True
# Redis reentrega lo que un worker reservó y no confirmó pasado este tiempo. Tiene que superar la
# cuenta regresiva más larga (remind_callback: 7200 s) o el recordatorio sale dos veces.
CELERY_BROKER_TRANSPORT_OPTIONS = {"visibility_timeout": 10800}
# Sin acks_late global: casi todas las tareas pagan (Sonnet, Apify) y una reentrega cobraría dos
# veces. Las consultas se recuperan con `reencolar_consultas_trabadas`; el resto, con el apagado
# tibio (`stop_grace_period` del worker en compose).
# Horarios en hora de Córdoba (CELERY_TIMEZONE). Lo edita solo el Despachante.
CELERY_BEAT_SCHEDULE: dict = {
    "daily_brief": {
        "task": "apps.bot.tasks.daily_brief",
        "schedule": crontab(hour=7, minute=30, day_of_week="mon-fri"),
    },
    "prospect_weekly": {
        "task": "apps.leads.tasks.prospect_weekly",
        "schedule": crontab(hour=2, minute=0, day_of_week="sun"),
    },
    "score_pending": {
        "task": "apps.llm.tasks.score_pending",
        "schedule": crontab(hour=4, minute=0, day_of_week="sun"),
    },
    "collect_scores": {
        "task": "apps.llm.tasks.collect_scores",
        "schedule": crontab(minute="*/30"),
    },
    "purge_transcripts": {
        "task": "apps.voice.tasks.purge_transcripts",
        "schedule": crontab(hour=3, minute=30),
    },
    "purge_old_previews": {
        "task": "apps.factory.tasks.purge_old_previews",
        "schedule": crontab(hour=3, minute=45),
    },
    "anonimizar_consultas": {
        "task": "apps.consultas.tasks.anonimizar_consultas_viejas",
        "schedule": crontab(hour=3, minute=50),
    },
    "reencolar_consultas": {
        "task": "apps.consultas.tasks.reencolar_consultas_trabadas",
        "schedule": crontab(minute="*/10"),
    },
    "marketing_limpiar_renders": {
        "task": "apps.marketing.tasks.limpiar_renders_viejos",
        "schedule": crontab(hour=3, minute=55),
    },
    "marketing_ideas_semanales": {
        "task": "apps.marketing.tasks.proponer_ideas_semanales",
        "schedule": crontab(hour=8, minute=0, day_of_week="mon"),
    },
    "ping_healthcheck": {
        "task": "core.tasks.ping_healthcheck",
        "schedule": crontab(minute="*/10"),
    },
}
# Monitor externo (ej. healthchecks.io): `core.tasks.ping_healthcheck` lo avisa cada 10 min.
HEALTHCHECK_PING_URL = env_or("HEALTHCHECK_PING_URL", "")

# --- Claves externas (vacías por defecto; nunca commitear valores reales) -----
ANTHROPIC_API_KEY = env("ANTHROPIC_API_KEY", default="")
# Only needed for user keys (sk-ant-usr-...) that are not scoped to a workspace.
ANTHROPIC_WORKSPACE_ID = env("ANTHROPIC_WORKSPACE_ID", default="")
GOOGLE_PLACES_KEY = env("GOOGLE_PLACES_KEY", default="")
APIFY_TOKEN = env("APIFY_TOKEN", default="")
TELEGRAM_BOT_TOKEN = env("TELEGRAM_BOT_TOKEN", default="")
TELEGRAM_OWNER_CHAT_ID = env("TELEGRAM_OWNER_CHAT_ID", default="")
TELEGRAM_WEBHOOK_SECRET = env("TELEGRAM_WEBHOOK_SECRET", default="")
NOTION_TOKEN = env("NOTION_TOKEN", default="")
VAPI_PUBLIC_KEY = env("VAPI_PUBLIC_KEY", default="")
VAPI_PRIVATE_KEY = env("VAPI_PRIVATE_KEY", default="")
VAPI_WEBHOOK_SECRET = env("VAPI_WEBHOOK_SECRET", default="")
CLOUDFLARE_API_TOKEN = env("CLOUDFLARE_API_TOKEN", default="")
CLOUDFLARE_TUNNEL_TOKEN = env("CLOUDFLARE_TUNNEL_TOKEN", default="")
CLOUDFLARE_ACCOUNT_ID = env("CLOUDFLARE_ACCOUNT_ID", default="")

# --- Landing (Fase 8) -----------------------------------------------------------
# "html": Sonnet escribe la página entera; "plantilla": flujo Next de siempre. Valor inválido -> "html".
LANDING_MODO = env_or("LANDING_MODO", "html").strip().lower()
if LANDING_MODO not in ("html", "plantilla"):
    LANDING_MODO = "html"

# --- Ulisao: consultas desde la web y Fábrica (Fase 9) --------------------------
# Fábrica apagada por defecto (/armar, /ig); la lee 9.T1.
FABRICA_ACTIVA = env_bool("FABRICA_ACTIVA", False)
# Orígenes CORS permitidos para POST /api/ulisao/consultas/ (vacío = sin CORS).
CONSULTAS_ORIGINS = [o.strip() for o in env_or("CONSULTAS_ORIGINS", "").split(",") if o.strip()]
CONSULTAS_MAX_POR_IP_HORA = int(env_or("CONSULTAS_MAX_POR_IP_HORA", "5"))
# Consultas que se aceptan por día en total (día de Córdoba); las demás reciben 429.
CONSULTAS_MAX_POR_DIA = int(env_or("CONSULTAS_MAX_POR_DIA", "30"))
# Días que se guardan los datos personales de una consulta (después se anonimiza; 0 = nunca).
CONSULTAS_RETENCION_DIAS = int(env_or("CONSULTAS_RETENCION_DIAS", "365"))
PLANES_MAX_POR_DIA = int(env_or("PLANES_MAX_POR_DIA", "10"))
# Techo mensual (USD) de lo que gastan los planes en Sonnet, dentro del presupuesto general.
PLANES_TOPE_MENSUAL_USD = float(env_or("PLANES_TOPE_MENSUAL_USD", "3"))

# --- Presupuesto --------------------------------------------------------------
MONTHLY_BUDGET_USD = float(env_or("MONTHLY_BUDGET_USD", "10"))
BUDGET_HARD_STOP_USD = float(env_or("BUDGET_HARD_STOP_USD", "9"))
# Tope propio de Apify (lo que gasta él solo): la prospección no se come lo de Anthropic.
APIFY_TOPE_MENSUAL_USD = float(env_or("APIFY_TOPE_MENSUAL_USD", "5"))

# Marketing (Fase 12): piezas de Instagram (reel/carrusel) con guion de Sonnet y render en Remotion.
MARKETING_ACTIVO = env_bool("MARKETING_ACTIVO", False)
MARKETING_TOPE_MENSUAL_USD = float(env_or("MARKETING_TOPE_MENSUAL_USD", "3"))
MARKETING_IDEAS_POR_SEMANA = int(env_or("MARKETING_IDEAS_POR_SEMANA", "5"))
MARKETING_RENDER_URL = env_or("MARKETING_RENDER_URL", "http://render:3000")
MARKETING_RENDER_TIMEOUT_S = int(env_or("MARKETING_RENDER_TIMEOUT_S", "600"))

# Places: tope propio de requests por mes (margen bajo las 1.000 gratis) y páginas por búsqueda.
PLACES_MONTHLY_REQUEST_LIMIT = int(env_or("PLACES_MONTHLY_REQUEST_LIMIT", "900"))
PLACES_MAX_PAGES = int(env_or("PLACES_MAX_PAGES", "1"))

# Fuente de leads de la prospección semanal: "apify" (Google Maps Scraper) o "places" (10.D1).
LEADS_SOURCE = env_or("LEADS_SOURCE", "apify")
APIFY_MAPS_MAX_PER_SEARCH = int(env_or("APIFY_MAPS_MAX_PER_SEARCH", "5"))
# Lugares por corrida con Apify: corren las búsquedas que hace más que no corren (rotan entre las
# activas) hasta juntar esto, p. ej. 70 / 5 por búsqueda = 14 búsquedas (~USD 0,36). 0 = no busca.
PROSPECCION_LUGARES_SEMANALES = int(env_or("PROSPECCION_LUGARES_SEMANALES", "70"))
# Instagram automático de los leads de cada corrida (leads-ig): el que enlaza su web (gratis) o
# Google + el perfil vía Apify (hasta ~USD 0,0085 por lead), validado contra el lead. false = solo /ig.
IG_AUTO_ACTIVO = env_bool("IG_AUTO_ACTIVO", True)
# Perfiles que se leen por lead buscando el suyo (USD 0,003 cada uno). Con 2, el peor mes pasa el tope de Apify.
IG_CANDIDATOS_MAX = int(env_or("IG_CANDIDATOS_MAX", "1"))
APIFY_MAPS_POLL_INTERVAL = int(env_or("APIFY_MAPS_POLL_INTERVAL", "10"))
APIFY_MAPS_TIMEOUT_S = int(env_or("APIFY_MAPS_TIMEOUT_S", "1200"))

# Voz: orígenes permitidos (CORS) para /voice/status, link de WhatsApp de respaldo y
# assistant id de Vapi si no hay uno sincronizado.
VOICE_WIDGET_ORIGINS = [o.strip() for o in env_or("VOICE_WIDGET_ORIGINS", "").split(",") if o.strip()]
VOICE_WHATSAPP_URL = env_or("VOICE_WHATSAPP_URL", "")
VAPI_ASSISTANT_ID = env_or("VAPI_ASSISTANT_ID", "")

# Fábrica: carpeta de builds (bajo /app, compartida con el servicio `builder`), plantillas y
# URL del builder de Node (vacío = automático: npm local o http://builder:8787).
BUILDS_DIR = BASE_DIR / "builds"
FACTORY_TEMPLATES_DIR = BASE_DIR / "templates_repo"
FACTORY_BUILDER_URL = env_or("FACTORY_BUILDER_URL", "")
# Secreto compartido con el servicio `builder` (header X-Builder-Token); sin él no compila.
BUILDER_TOKEN = env_or("BUILDER_TOKEN", "")

# Google Calendar (4.P2): OAuth de una cuenta; el token se guarda cifrado con GOOGLE_TOKEN_KEY
# (obligatoria en prod si hay GOOGLE_OAUTH_CLIENT_ID; en dev, vacía = SECRET_KEY). Franjas: días
# ISO (1 = lunes) y horas, separadas por ";".
GOOGLE_OAUTH_CLIENT_ID = env_or("GOOGLE_OAUTH_CLIENT_ID", "")
GOOGLE_OAUTH_CLIENT_SECRET = env_or("GOOGLE_OAUTH_CLIENT_SECRET", "")
GOOGLE_CALENDAR_ID = env_or("GOOGLE_CALENDAR_ID", "primary")
GOOGLE_TOKEN_KEY = env_or("GOOGLE_TOKEN_KEY", "")
CALENDAR_SLOTS = env_or("CALENDAR_SLOTS", "1-5 18:00-21:00")

# --- Implementaciones activas de cada puerto (core.contracts.registry) ----------
# {puerto: "ruta.dotted.a.ClaseOFactory"}. Lo que falta o está vacío usa el fake.
# Puertos: lead_repository, llm_client, notifier, calendar, personal_context,
# personal_writer, call_log, service_builder, instagram_source. Lo edita solo el Despachante.
JARVIS_PORTS: dict[str, str] = {
    "notifier": "apps.bot.notifier.TelegramNotifier",
    "lead_repository": "apps.leads.repository.DjangoLeadRepository",
    "llm_client": "apps.llm.client.AnthropicLLMClient",
    "call_log": "apps.voice.call_log.DjangoCallLog",
    "personal_context": "apps.personal.context.NotionPersonalContext",
    "personal_writer": "apps.personal.context.NotionPersonalContext",
    "service_builder": "apps.factory.builder.TemplateServiceBuilder",
    "calendar": "apps.personal.calendar.GoogleCalendar",
    "instagram_source": "apps.leads.instagram.ApifyInstagramSource",
    "instagram_photo_store": "apps.leads.instagram_photos.DjangoInstagramPhotoStore",
    "work_plan_writer": "apps.personal.notion_plan.NotionWorkPlanWriter",
    "pieza_renderer": "apps.marketing.renderer.HttpPiezaRenderer",
}

# --- Panel Ulisao (Fase 11) -----------------------------------------------------
# "notion": el contexto personal y los planes viven en Notion (como hasta ahora);
# "db": viven en la base (`apps.estudio`) y se ven en el panel. Valor inválido -> "notion".
PERSONAL_BACKEND = env_or("PERSONAL_BACKEND", "notion").strip().lower()
if PERSONAL_BACKEND not in ("notion", "db"):
    PERSONAL_BACKEND = "notion"
if PERSONAL_BACKEND == "db":
    JARVIS_PORTS.update(
        {
            "personal_context": "apps.estudio.adapters.DbPersonalContext",
            "personal_writer": "apps.estudio.adapters.DbPersonalContext",
            "work_plan_writer": "apps.estudio.adapters.DbWorkPlanWriter",
        }
    )

# Bases de Notion que lee `manage.py importar_notion` ({nombre: id}); JSON en el entorno.
NOTION_IMPORT_DBS: dict[str, str] = {
    "Trabajo": "2172354e48f349e58f710652106318cb",
    "Compromisos y agenda": "efa1a70c7f7d4286bf830c07226e66bd",
    "Ideas": "694a2aef2d03471c95b0cb3a53399aed",
    "Proyectos personales": "997fb184249645b39ef02ce676d6a980",
    "Contactos": "1688de77fe714e189ac98dfeb43de9f2",
    "Finanzas": "a04b3d233a824add9e81133216260f94",
    "Planes": "c8c779374c0447358fe956397d4a9580",
    "Contenido": "4c79269365374a57839696cf3a7cd248",
}
_import_dbs = env_or("NOTION_IMPORT_DBS", "")
if _import_dbs:
    NOTION_IMPORT_DBS = json.loads(_import_dbs)

# Archivos subidos o descargados (fotos de Instagram de los leads, 6.D1). En Docker,
# BASE_DIR es el bind mount del repo, así que sobreviven a recrear los contenedores.
MEDIA_ROOT = Path(env_or("MEDIA_ROOT", str(BASE_DIR / "media")))

# Landing: usar las fotos útiles del Instagram del lead en hero y galería (6.F3).
# El preview es noindex y lo ve el dueño en persona; para publicar, su permiso.
LANDING_USAR_FOTOS_IG = env_bool("LANDING_USAR_FOTOS_IG", True)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": env_or("LOG_LEVEL", "INFO")},
    # httpx/httpcore log full request URLs at INFO/DEBUG, and Telegram URLs embed the bot token.
    "loggers": {
        "httpx": {"level": "WARNING"},
        "httpcore": {"level": "WARNING"},
    },
}
