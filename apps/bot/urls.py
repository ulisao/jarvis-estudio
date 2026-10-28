"""URLs del bot. Se incluyen en `core/urls.py` con `path("tg/", include("apps.bot.urls"))`."""

from django.urls import path

from . import views

app_name = "bot"

urlpatterns = [
    path("llamar/<str:numero>", views.call_redirect, name="call_redirect"),
    # Ruta fija: el secreto va solo en el header (las rutas quedan en el access log).
    path("webhook/", views.webhook, name="webhook"),
    # Ruta vieja con el secreto en el path: sigue andando (con el header) hasta que se vuelva
    # a correr `set_telegram_webhook`. Borrarla cuando el webhook esté en la ruta fija.
    path("<str:secret>", views.webhook_legacy, name="webhook_legacy"),
]
