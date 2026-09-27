"""URLs de voz. Se incluyen en `core/urls.py` con `path("voice/", include("apps.voice.urls"))`."""

from django.urls import path

from . import views

app_name = "voice"

urlpatterns = [
    path("webhook", views.webhook, name="webhook"),
    path("status", views.status, name="status"),
    path("widget/<str:name>", views.widget_file, name="widget_file"),
]
