from django.contrib import admin
from django.urls import include, path

from core.views import healthz

urlpatterns = [
    path("healthz", healthz, name="healthz"),
    path("admin/", admin.site.urls),
    path("tg/", include("apps.bot.urls")),
    path("voice/", include("apps.voice.urls")),
    path("api/ulisao/", include("apps.consultas.urls")),
    path("panel/", include("apps.panel.urls")),
]
