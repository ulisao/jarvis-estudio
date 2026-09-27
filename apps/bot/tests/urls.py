"""URLconf de tests: simula la línea propuesta para `core/urls.py`."""

from django.urls import include, path

urlpatterns = [path("tg/", include("apps.bot.urls"))]
