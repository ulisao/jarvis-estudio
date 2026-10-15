import logging

import pytest
from django.apps import apps
from django.conf import settings

ENV_VARS = [
    "ANTHROPIC_API_KEY",
    "GOOGLE_PLACES_KEY",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_OWNER_CHAT_ID",
    "TELEGRAM_WEBHOOK_SECRET",
    "NOTION_TOKEN",
    "VAPI_PUBLIC_KEY",
    "VAPI_PRIVATE_KEY",
    "VAPI_WEBHOOK_SECRET",
    "CLOUDFLARE_API_TOKEN",
    "CLOUDFLARE_TUNNEL_TOKEN",
    "CLOUDFLARE_ACCOUNT_ID",
    "MONTHLY_BUDGET_USD",
    "BUDGET_HARD_STOP_USD",
    "PUBLIC_BASE_URL",
    "REDIS_URL",
]


@pytest.mark.django_db
def test_admin_login_responde_200(client):
    resp = client.get("/admin/login/")
    assert resp.status_code == 200


def test_settings_de_test():
    assert settings.DATABASES["default"]["ENGINE"] == "django.db.backends.sqlite3"
    assert settings.CELERY_TASK_ALWAYS_EAGER is True
    assert settings.TIME_ZONE == "America/Argentina/Cordoba"
    assert settings.LANGUAGE_CODE == "es-ar"


@pytest.mark.parametrize("name", ENV_VARS)
def test_settings_exponen_variables(name):
    assert hasattr(settings, name)


def test_apps_instaladas():
    for label in ["leads", "llm", "bot", "voice", "factory", "personal"]:
        assert apps.get_app_config(label).name == f"apps.{label}"


@pytest.mark.parametrize("name", ["httpx", "httpcore"])
def test_logs_http_no_filtran_tokens_en_la_url(name):
    # httpx logs every request URL at INFO; Telegram URLs carry the bot token.
    assert not logging.getLogger(name).isEnabledFor(logging.INFO)


def test_env_example_tiene_todas_las_variables():
    text = (settings.BASE_DIR / ".env.example").read_text()
    for name in ENV_VARS + ["DJANGO_SECRET_KEY", "DJANGO_DEBUG", "DJANGO_ALLOWED_HOSTS", "DATABASE_URL"]:
        assert f"{name}=" in text, name
