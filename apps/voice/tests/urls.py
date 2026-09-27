"""URLs para los tests de voz (el Despachante agrega `voice/` a `core/urls.py`)."""

from django.urls import include, path

urlpatterns = [path("voice/", include("apps.voice.urls"))]
