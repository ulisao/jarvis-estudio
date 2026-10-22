import pytest
from django.contrib import admin

from apps.consultas.models import Consulta

pytestmark = pytest.mark.django_db


def test_registrado_con_filtros_y_accion():
    ma = admin.site._registry[Consulta]
    assert "estado" in ma.list_filter and "necesidad" in ma.list_filter
    assert "regenerar_plan" in ma.actions


def test_accion_regenerar(rf, notifier, llm, writer, django_capture_on_commit_callbacks):
    from django.contrib.messages.storage.fallback import FallbackStorage

    c = Consulta.objects.create(nombre="A", necesidad="web", contacto="1")
    ma = admin.site._registry[Consulta]
    request = rf.post("/admin/")
    request.session = {}
    request._messages = FallbackStorage(request)
    with django_capture_on_commit_callbacks(execute=True):
        ma.regenerar_plan(request, Consulta.objects.all())
    c.refresh_from_db()
    assert c.estado == "plan_listo"
    assert len(writer.published) == 1
    assert all("Consulta nueva" not in m.text for m in notifier.sent)


def test_ip_hash_solo_lectura():
    assert "ip_hash" in admin.site._registry[Consulta].readonly_fields


def test_admin_muestra_instagram():
    ma = admin.site._registry[Consulta]
    assert "instagram" in ma.list_display
    assert "instagram" in ma.search_fields
