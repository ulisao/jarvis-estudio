from .base import *  # noqa: F401,F403
from .base import env_bool, env_or, with_public_host

DEBUG = env_bool("DJANGO_DEBUG", True)
SECRET_KEY = env_or("DJANGO_SECRET_KEY", "dev-insecure-no-usar-en-prod")
ALLOWED_HOSTS = with_public_host(
    [h.strip() for h in env_or("DJANGO_ALLOWED_HOSTS", "*").split(",") if h.strip()]
)
