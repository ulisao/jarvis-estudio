"""2.V6: resolver callbacks pendientes ("Para devolver")."""

import pytest

from apps.voice.call_log import DjangoCallLog
from apps.voice.models import Call
from apps.voice.services import resolve_callback

pytestmark = pytest.mark.django_db


def _call(vid="v1", **kw):
    kw.setdefault("reportado", True)
    kw.setdefault("callback_pendiente", True)
    return Call.objects.create(vapi_call_id=vid, nombre="Ana", **kw)


def test_resolve_marca_y_achica_la_lista():
    a, b = _call("a"), _call("b")
    assert len(DjangoCallLog().pending_callbacks()) == 2
    assert resolve_callback(a.pk) is True
    a.refresh_from_db()
    assert a.callback_pendiente is False and a.callback_resuelto_en is not None
    assert [c.id for c in DjangoCallLog().pending_callbacks()] == [b.pk]


def test_resolve_idempotente_no_pisa_timestamp():
    a = _call()
    assert resolve_callback(a.pk) is True
    first = Call.objects.get(pk=a.pk).callback_resuelto_en
    assert resolve_callback(a.pk) is False
    assert Call.objects.get(pk=a.pk).callback_resuelto_en == first


def test_resolve_inexistente_o_sin_pendiente():
    assert resolve_callback(9999) is False
    c = _call(callback_pendiente=False)
    assert resolve_callback(c.pk) is False
    assert Call.objects.get(pk=c.pk).callback_resuelto_en is None


def test_admin_accion_marcar_devuelto(admin_client):
    a, b = _call("a"), _call("b")
    r = admin_client.post(
        "/admin/voice/call/",
        {"action": "marcar_devuelto", "_selected_action": [a.pk]},
    )
    assert r.status_code == 302
    assert not Call.objects.get(pk=a.pk).callback_pendiente
    assert Call.objects.get(pk=b.pk).callback_pendiente
