from django.urls import path

from . import views

app_name = "consultas"

urlpatterns = [
    path("consultas/", views.consultas, name="consultas"),
]
