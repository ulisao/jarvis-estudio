from django.contrib import admin
from django.urls import include, path

from apps.marketing.publico import ig_media
from core.views import healthz

urlpatterns = [
    path("healthz", healthz, name="healthz"),
    path("admin/", admin.site.urls),
    path("tg/", include("apps.bot.urls")),
    path("api/ulisao/", include("apps.consultas.urls")),
    path("panel/", include("apps.panel.urls")),
    # Archivos firmados de piezas aprobadas para que Instagram los baje (publicar en IG, 2026-12).
    path("ig/m/<str:firma>", ig_media, name="ig_media"),
]
