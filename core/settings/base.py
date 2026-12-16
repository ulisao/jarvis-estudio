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
    "apps.personal",
    "apps.consultas",
    "apps.estudio",
    "apps.panel",
    "apps.marketing",
    "apps.archivos",
    "apps.sistema",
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
# límite en el decorador (procesar_consulta, prospect_weekly, enriquecer_instagram).
CELERY_TASK_SOFT_TIME_LIMIT = 300
CELERY_TASK_TIME_LIMIT = 360
# Ningún código de producción hace `.get()` de una tarea: no se guardan resultados en Redis.
CELERY_TASK_IGNORE_RESULT = True
# Redis reentrega lo que un worker reservó y no confirmó pasado este tiempo. Tiene que superar la
# cuenta regresiva más larga de una tarea (hoy ninguna; margen de 3 h) o saldría dos veces.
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
    "dossiers_semanales": {
        "task": "apps.leads.tasks.dossiers_semanales",
        "schedule": crontab(hour=6, minute=0, day_of_week="mon"),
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
    "publicaciones_del_dia": {
        "task": "apps.estudio.tasks.enviar_publicaciones_del_dia",
        "schedule": crontab(minute="*/15"),
    },
    "seguimiento_leads": {
        "task": "apps.estudio.tasks.seguimiento_leads",
        "schedule": crontab(hour=9, minute=0),
    },
    "revision_semanal": {
        "task": "apps.estudio.tasks.revision_semanal",
        "schedule": crontab(hour=19, minute=0, day_of_week="sun"),
    },
    "monitor_webs": {
        "task": "apps.estudio.tasks.monitor_webs",
        "schedule": crontab(minute="*/15"),
    },
    "marketing_metricas_ig": {
        "task": "apps.marketing.tasks.sincronizar_metricas_ig",
        "schedule": crontab(hour=5, minute=10),
    },
    "marketing_radar_semanal": {
        "task": "apps.marketing.tasks.radar_semanal",
        "schedule": crontab(hour=21, minute=10, day_of_week="sun"),
    },
    "marketing_guiones_reels": {
        "task": "apps.marketing.tasks.guiones_reels_semana",
        # Viernes: Ulises graba los reels hablados el fin de semana para la semana que viene.
        "schedule": crontab(hour=10, minute=0, day_of_week="fri"),
    },
    "marketing_piezas_semana": {
        "task": "apps.marketing.tasks.generar_piezas_semana",
        "schedule": crontab(hour=8, minute=40, day_of_week="mon"),
    },
    "marketing_plan_semanal": {
        "task": "apps.marketing.tasks.plan_semanal",
        "schedule": crontab(hour=8, minute=50, day_of_week="mon"),
    },
    "marketing_preparar_piezas": {
        "task": "apps.marketing.tasks.preparar_piezas",
        "schedule": crontab(hour="13,18", minute=0),
    },
    "marketing_recordatorio_publicar": {
        "task": "apps.marketing.tasks.recordatorio_publicar",
        "schedule": crontab(hour=9, minute=0),
    },
    "backup_drive": {
        "task": "core.tasks.backup_drive",
        "schedule": crontab(hour=4, minute=20),
    },
    "marketing_publicar_ig": {
        "task": "apps.marketing.tasks.publicar_programadas",
        "schedule": crontab(minute="*/5"),
    },
    "marketing_enviar_tiktok": {
        "task": "apps.marketing.tasks.enviar_tiktok",
        "schedule": crontab(minute="2-59/5"),
    },
    "marketing_entrega_drive": {
        "task": "apps.marketing.tasks.entrega_semanal",
        "schedule": crontab(hour=10, minute=0, day_of_week="mon"),
    },
    "marketing_videos_entrada": {
        "task": "apps.marketing.tasks.procesar_videos_entrada",
        "schedule": crontab(minute="5,35"),
    },
    "marketing_limpiar_videos": {
        "task": "apps.marketing.tasks.limpiar_videos",
        "schedule": crontab(hour=4, minute=5),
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
CLOUDFLARE_TUNNEL_TOKEN = env("CLOUDFLARE_TUNNEL_TOKEN", default="")

# --- Ulisao: consultas desde la web (Fase 9) -------------------------------------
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
# Presupuesto automático (apps/estudio/negocio.py): cuando el plan de una consulta queda listo se arma
# un borrador con horas del plan × este precio (ARS por hora). 0 = ítems en 0 para completar a mano.
PRESUPUESTO_PRECIO_HORA_ARS = env_or("PRESUPUESTO_PRECIO_HORA_ARS", "0")

# --- Presupuesto --------------------------------------------------------------
# 2026-12-05: sube de 10/9 a 15/14 para el dossier y la demo automática de los mejores leads.
MONTHLY_BUDGET_USD = float(env_or("MONTHLY_BUDGET_USD", "15"))
BUDGET_HARD_STOP_USD = float(env_or("BUDGET_HARD_STOP_USD", "14"))
# Tope propio de Apify (lo que gasta él solo): la prospección no se come lo de Anthropic.
APIFY_TOPE_MENSUAL_USD = float(env_or("APIFY_TOPE_MENSUAL_USD", "5"))

# Marketing (Fase 12): piezas de Instagram (reel/carrusel) con guion de Sonnet y render en Remotion.
MARKETING_ACTIVO = env_bool("MARKETING_ACTIVO", False)
MARKETING_TOPE_MENSUAL_USD = float(env_or("MARKETING_TOPE_MENSUAL_USD", "3"))
MARKETING_IDEAS_POR_SEMANA = int(env_or("MARKETING_IDEAS_POR_SEMANA", "5"))
MARKETING_RENDER_URL = env_or("MARKETING_RENDER_URL", "http://render:3000")
MARKETING_RENDER_TIMEOUT_S = int(env_or("MARKETING_RENDER_TIMEOUT_S", "1500"))  # un reel de 45 s en ARM tarda minutos
# Control de calidad del render (apps/marketing/calidad.py): tamaño, fps, duración y audio antes de `listo`.
MARKETING_CONTROL_CALIDAD = env_bool("MARKETING_CONTROL_CALIDAD", True)
# Crítico del guion (apps/marketing/critico.py): Haiku puntúa antes del render y pide hasta N reescrituras.
MARKETING_CRITICO_ACTIVO = env_bool("MARKETING_CRITICO_ACTIVO", True)
MARKETING_CRITICO_RONDAS = int(env_or("MARKETING_CRITICO_RONDAS", "2"))
MARKETING_CRITICO_TOPE_MENSUAL_USD = float(env_or("MARKETING_CRITICO_TOPE_MENSUAL_USD", "0.5"))
# Radar de competencia (2026-12): cada domingo lee con Apify los últimos 12 posts de las cuentas de
# referencia (admin -> Cuentas de referencia), marca los que rinden muy por encima de la mediana de su
# cuenta y Sonnet escribe un brief que llega por Telegram y alimenta las ideas del lunes.
# Costo: un perfil de Apify por cuenta (~USD 0,003) + un brief de Sonnet (~USD 0,10) por semana.
RADAR_ACTIVO = env_bool("RADAR_ACTIVO", False)
RADAR_CUENTAS_MAX = int(env_or("RADAR_CUENTAS_MAX", "12"))
RADAR_TOPE_MENSUAL_USD = float(env_or("RADAR_TOPE_MENSUAL_USD", "1"))
# Análisis de los posts que explotaron (apps/marketing/analisis.py): Haiku con caption y portada.
RADAR_ANALISIS_POR_SEMANA = int(env_or("RADAR_ANALISIS_POR_SEMANA", "6"))
RADAR_ANALISIS_TOPE_MENSUAL_USD = float(env_or("RADAR_ANALISIS_TOPE_MENSUAL_USD", "0.5"))
# Métricas automáticas del Instagram del estudio (API de Instagram). INSTAGRAM_LOGIN: "unificado"
# (apps nuevas de Meta, graph.facebook.com, token que no vence) o "instagram" (apps viejas,
# graph.instagram.com, token de 60 días que Jarvis renueva solo). Jarvis guarda el token cifrado.
INSTAGRAM_ACCESS_TOKEN = env("INSTAGRAM_ACCESS_TOKEN", default="")
INSTAGRAM_LOGIN = env_or("INSTAGRAM_LOGIN", "unificado")
INSTAGRAM_USER_ID = env_or("INSTAGRAM_USER_ID", "")
INSTAGRAM_API_VERSION = env_or("INSTAGRAM_API_VERSION", "v26.0")
INSTAGRAM_METRICAS_DIAS = int(env_or("INSTAGRAM_METRICAS_DIAS", "90"))
# Publicar en Instagram lo aprobado (apps/marketing/publicar.py). false: lo aprobado queda programado
# pero no se sube (hasta tener el permiso instagram_content_publish y la ruta /ig/ en el túnel).
IG_PUBLICAR_ACTIVO = env_bool("IG_PUBLICAR_ACTIVO", False)
# TikTok en modo borrador (apps/marketing/tiktok.py): reels y carruseles aprobados van a la bandeja de
# TikTok y Ulises toca Publicar en la app. Claves de la app de developers.tiktok.com (Login Kit +
# Content Posting API, permiso video.upload). TIKTOK_REDIRECT_URI vacío = PANEL_BASE_URL +
# /panel/marketing/tiktok/volver/ (tiene que estar igual en la app de TikTok).
TIKTOK_CLIENT_KEY = env("TIKTOK_CLIENT_KEY", default="")
TIKTOK_CLIENT_SECRET = env("TIKTOK_CLIENT_SECRET", default="")
TIKTOK_REDIRECT_URI = env_or("TIKTOK_REDIRECT_URI", "")
TIKTOK_ACTIVO = env_bool("TIKTOK_ACTIVO", False)
# Voz de los reels animados (apps/marketing/voz.py), gratis: "auto" = Gemini si hay GEMINI_API_KEY
# (capa gratis de AI Studio, la más expresiva), si no o si falla Piper; "gemini"; "piper" = voz local
# de hombre (se baja sola); "google" = Cloud TTS Chirp 3 HD (GOOGLE_TTS_API_KEY);
# vacío = sin voz (subtítulos). Los tiempos de cada palabra salen de Whisper local.
VOZ_MOTOR = env_or("VOZ_MOTOR", "auto")
GEMINI_API_KEY = env("GEMINI_API_KEY", default="")
GEMINI_TTS_MODELO = env_or("GEMINI_TTS_MODELO", "gemini-3.1-flash-tts-preview")
GEMINI_TTS_VOZ = env_or("GEMINI_TTS_VOZ", "Achird")  # hombre, "friendly"
VOZ_ESTILO = env_or("VOZ_ESTILO", "")  # vacío: locutor argentino de reels, con energía (voz.ESTILO)
# Escenas donde el texto en pantalla ya cubre esta parte de lo que dice la voz van sin subtítulos.
VOZ_UMBRAL_SIN_SUBTITULOS = float(env_or("VOZ_UMBRAL_SIN_SUBTITULOS", "0.7"))
VOZ_PIPER_MODELO = env_or("VOZ_PIPER_MODELO", "es_MX-ald-medium")  # hombre (la argentina es de mujer)
VOZ_PIPER_VELOCIDAD = float(env_or("VOZ_PIPER_VELOCIDAD", "0.95"))  # <1 más rápido
# Modelos locales (Piper, Whisper): en Docker van al volumen `modelos` (/home/jarvis/.cache), no a
# /app: el repo montado desde el host puede no ser escribible para el usuario del contenedor.
MODELOS_DIR = Path(env_or("MODELOS_DIR", str(Path.home() / ".cache" / "jarvis")))
VOZ_MODELOS_DIR = env_or("VOZ_MODELOS_DIR", str(MODELOS_DIR / "piper"))
GOOGLE_TTS_API_KEY = env("GOOGLE_TTS_API_KEY", default="")
GOOGLE_TTS_VOZ = env_or("GOOGLE_TTS_VOZ", "es-US-Chirp3-HD-Charon")
GOOGLE_TTS_VELOCIDAD = float(env_or("GOOGLE_TTS_VELOCIDAD", "1.08"))
# Contenido completo (2026-12): guiones de reels hablados (Sonnet, lunes), piezas renderizadas
# solas desde el banco de ideas, edición de videos crudos (FFmpeg + faster-whisper, local, sin
# costo de API) y entrega semanal en una carpeta de Google Drive (usa el OAuth de Google Calendar
# con el permiso de Drive: volver a correr `manage.py google_calendar_auth`).
GUIONES_POR_SEMANA = int(env_or("GUIONES_POR_SEMANA", "2"))
GUIONES_TOPE_MENSUAL_USD = float(env_or("GUIONES_TOPE_MENSUAL_USD", "1"))
MARKETING_AUTOGENERAR = int(env_or("MARKETING_AUTOGENERAR", "2"))
# Reintentos automáticos por pieza y por día cuando un render del plan falla (apps/marketing/preparar.py).
PREPARAR_INTENTOS_DIA = int(env_or("PREPARAR_INTENTOS_DIA", "3"))
DRIVE_ACTIVO = env_bool("DRIVE_ACTIVO", False)
DRIVE_CARPETA_RAIZ = env_or("DRIVE_CARPETA_RAIZ", "Jarvis · Estudio Baretta")
# Backup diario de la base a <DRIVE_CARPETA_RAIZ>/Backups (core/backup.py). Necesita Google autorizado con Drive.
BACKUP_DRIVE_ACTIVO = env_bool("BACKUP_DRIVE_ACTIVO", False)
BACKUP_DRIVE_GUARDAR = int(env_or("BACKUP_DRIVE_GUARDAR", "14"))
BACKUP_MIN_BYTES = int(env_or("BACKUP_MIN_BYTES", "5000"))
VIDEO_WHISPER_MODELO = env_or("VIDEO_WHISPER_MODELO", "small")
VIDEO_MODELOS_DIR = env_or("VIDEO_MODELOS_DIR", str(MODELOS_DIR / "whisper"))
VIDEO_MAX_S = int(env_or("VIDEO_MAX_S", "600"))
VIDEO_SILENCIO_DB = int(env_or("VIDEO_SILENCIO_DB", "-35"))
VIDEO_SILENCIO_MIN_S = float(env_or("VIDEO_SILENCIO_MIN_S", "0.6"))
VIDEO_CAPTION_ACTIVO = env_bool("VIDEO_CAPTION_ACTIVO", True)
# Equipo de marketing (2026-12): plan semanal (lunes 08:50) con días, horas y formato por lugar
# (apps/marketing/plan.py + calendario.py) y radar de virales por hashtag dentro del radar del
# domingo (apps/marketing/tendencias.py, Apify ~USD 0,16 por semana con los defaults).
PLAN_FEED_POR_SEMANA = int(env_or("PLAN_FEED_POR_SEMANA", "5"))
PLAN_REELS_POR_SEMANA = int(env_or("PLAN_REELS_POR_SEMANA", "3"))
# De los reels, cuántos son animados con voz (los hace Jarvis); el resto son hablados (los grabás vos).
PLAN_REELS_ANIMADOS_POR_SEMANA = int(env_or("PLAN_REELS_ANIMADOS_POR_SEMANA", "2"))
PLAN_HISTORIAS_POR_SEMANA = int(env_or("PLAN_HISTORIAS_POR_SEMANA", "3"))
CALENDARIO_DIAS = int(env_or("CALENDARIO_DIAS", "120"))
TENDENCIAS_ACTIVO = env_bool("TENDENCIAS_ACTIVO", True)
TENDENCIAS_HASHTAGS = env_or(
    "TENDENCIAS_HASHTAGS",
    "emprendedoresargentinos,pymesargentinas,marketingdigital,emprendimiento,inteligenciaartificial,diseñoweb",
)
TENDENCIAS_REELS_POR_HASHTAG = int(env_or("TENDENCIAS_REELS_POR_HASHTAG", "6"))
TENDENCIAS_POSTS_POR_HASHTAG = int(env_or("TENDENCIAS_POSTS_POR_HASHTAG", "4"))
TENDENCIAS_DIAS = int(env_or("TENDENCIAS_DIAS", "30"))
TENDENCIAS_GUARDAR = int(env_or("TENDENCIAS_GUARDAR", "10"))
# Publicación del día: Ulisao manda a Telegram las placas y el caption de las piezas programadas
# para hoy (hora de Córdoba) a la hora de la pieza, o a esta si no tiene. Independiente de MARKETING_ACTIVO.
PUBLICACION_AVISOS_ACTIVO = env_bool("PUBLICACION_AVISOS_ACTIVO", True)
PUBLICACION_HORA_DEFAULT = env_or("PUBLICACION_HORA_DEFAULT", "19:00")

# Agentes del estudio (S6), cada uno con su interruptor. Todos usan Haiku vía `core.costs`, salvo el
# monitor de webs (sin IA). Nunca mandan nada a terceros: los borradores son para Ulises.
# Seguimiento: lead/consulta sin respuesta hace SEGUIMIENTO_DIAS días -> borrador de WhatsApp por
# Telegram (a lo sumo 1 por lead/consulta cada SEGUIMIENTO_DIAS días y SEGUIMIENTO_MAX_POR_CORRIDA por corrida).
SEGUIMIENTO_ACTIVO = env_bool("SEGUIMIENTO_ACTIVO", True)
SEGUIMIENTO_DIAS = int(env_or("SEGUIMIENTO_DIAS", "3"))
SEGUIMIENTO_MAX_POR_CORRIDA = int(env_or("SEGUIMIENTO_MAX_POR_CORRIDA", "5"))
# Revisión semanal (domingo 19:00): números de la semana + 3 sugerencias concretas.
REVISION_SEMANAL_ACTIVA = env_bool("REVISION_SEMANAL_ACTIVA", True)
# Monitor de webs de clientes (`Contacto.web`): chequeo cada 15 min, avisa solo al cambiar de estado.
MONITOR_WEBS_ACTIVO = env_bool("MONITOR_WEBS_ACTIVO", True)
MONITOR_WEBS_TIMEOUT_S = float(env_or("MONITOR_WEBS_TIMEOUT_S", "10"))

# Datos del estudio que salen en el PDF de los presupuestos (S5). `ESTUDIO_DATOS` es un JSON que se
# mezcla sobre los defaults (cualquier subconjunto de claves); lo vacío no se imprime.
ESTUDIO_DATOS = {
    "nombre": "Estudio Baretta", "web": "estudiobaretta.com.ar", "email": "", "telefono": "",
    "cuit": "", "condicion_iva": "", "ciudad": "Marcos Juárez, Córdoba", "firma": "Baretta",
}
_estudio_datos = env_or("ESTUDIO_DATOS", "")
if _estudio_datos:
    ESTUDIO_DATOS.update({str(k): str(v) for k, v in json.loads(_estudio_datos).items()})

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
# Dossier de los mejores leads (13.D2): lunes 06:00, los DEMOS_POR_SEMANA de mejor puntaje
# (>= DEMOS_SCORE_MIN) sin dossier. Tope propio de lo que gastan en Claude (dentro del general).
# Desde 2026-12-07 no se arman demos: el panel da un brief para diseñarlas con Claude a mano.
DEMOS_ACTIVO = env_bool("DEMOS_ACTIVO", True)
CONSEJOS_ACTIVO = env_bool("CONSEJOS_ACTIVO", True)
DEMOS_POR_SEMANA = int(env_or("DEMOS_POR_SEMANA", "3"))
DEMOS_SCORE_MIN = int(env_or("DEMOS_SCORE_MIN", "70"))
DEMOS_TOPE_MENSUAL_USD = float(env_or("DEMOS_TOPE_MENSUAL_USD", "2"))
DOSSIER_BUSQUEDAS_MAX = int(env_or("DOSSIER_BUSQUEDAS_MAX", "4"))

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
# Avisos (2026-12): todo queda en el panel (/panel/avisos/). true = también se mandan por Telegram.
AVISOS_TELEGRAM = env_bool("AVISOS_TELEGRAM", False)

# Puertos: lead_repository, llm_client, notifier, calendar, personal_context,
# personal_writer, instagram_source, instagram_photo_store, work_plan_writer, pieza_renderer. Lo edita solo el Despachante.
JARVIS_PORTS: dict[str, str] = {
    "notifier": "apps.bot.notifier.PanelNotifier",
    "lead_repository": "apps.leads.repository.DjangoLeadRepository",
    "llm_client": "apps.llm.client.AnthropicLLMClient",
    "personal_context": "apps.personal.context.NotionPersonalContext",
    "personal_writer": "apps.personal.context.NotionPersonalContext",
    "calendar": "apps.personal.calendar.GoogleCalendar",
    "instagram_source": "apps.leads.instagram.ApifyInstagramSource",
    "instagram_photo_store": "apps.leads.instagram_photos.DjangoInstagramPhotoStore",
    "work_plan_writer": "apps.personal.notion_plan.NotionWorkPlanWriter",
    "pieza_renderer": "apps.marketing.renderer.HttpPiezaRenderer",
}

# --- Panel Ulisao (Fase 11) -----------------------------------------------------
# "db" (default desde 2026-12): el contexto personal y los planes viven en la base (`apps.estudio`) y
# se ven en el panel. "notion": como antes (solo si alguien lo pide explícito). Valor inválido -> "db".
PERSONAL_BACKEND = env_or("PERSONAL_BACKEND", "db").strip().lower()
if PERSONAL_BACKEND not in ("notion", "db"):
    PERSONAL_BACKEND = "db"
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
# Adjuntos del panel (S2): tamaño máximo por archivo en MB. Sin MEDIA_URL público: solo vistas staff.
ADJUNTOS_MAX_MB = int(env_or("ADJUNTOS_MAX_MB", "100"))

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
