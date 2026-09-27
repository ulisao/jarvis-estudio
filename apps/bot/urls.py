"""URLs del bot. Se incluyen en `core/urls.py` con `path("tg/", include("apps.bot.urls"))`."""

from django.urls import path

from . import views

app_name = "bot"

urlpatterns = [
    path("llamar/<str:numero>", views.call_redirect, name="call_redirect"),
    path("<str:secret>", views.webhook, name="webhook"),
]
