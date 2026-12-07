"""Avisos en el panel (2026-12): el notifier guarda, el panel muestra y los botones funcionan."""

from unittest import mock

import pytest
from django.urls import reverse

from apps.bot.models import Aviso
from apps.bot.notifier import PanelNotifier
from core.contracts.types import Button, MediaItem

pytestmark = pytest.mark.django_db


def test_el_notifier_guarda_el_aviso_y_no_usa_telegram(settings):
    settings.AVISOS_TELEGRAM = False
    tg = mock.Mock()
    n = PanelNotifier(telegram=tg)
    sent = n.send("Hola *Ulises*", [[Button("Construir igual", callback_data="demo:5:construir")],
                                     [Button("Ver", url="https://example.com")]])
    a = Aviso.objects.get(pk=sent.message_id)
    assert a.texto == "Hola *Ulises*"
    assert a.botones == [[{"text": "Construir igual", "callback_data": "demo:5:construir"}],
                         [{"text": "Ver", "url": "https://example.com"}]]
    tg.send.assert_not_called()


def test_con_avisos_telegram_tambien_manda_y_si_falla_igual_guarda(settings):
    settings.AVISOS_TELEGRAM = True
    tg = mock.Mock()
    tg.send.side_effect = RuntimeError("telegram caído")
    PanelNotifier(telegram=tg).send("x")
    tg.send.assert_called_once()
    assert Aviso.objects.count() == 1


def test_media_queda_como_aviso_con_archivos(settings, tmp_path):
    settings.AVISOS_TELEGRAM = False
    f = tmp_path / "demo.html"
    f.write_text("hola")
    PanelNotifier().send_media([MediaItem(path=str(f), name="demo.html", kind="document")])
    assert Aviso.objects.get().archivos[0]["name"] == "demo.html"


def test_el_panel_lista_avisos_y_marca_leidos(staff_client):
    Aviso.objects.create(texto="Prospección: 70 lugares")
    html = staff_client.get(reverse("panel:avisos")).content.decode()
    assert "Prospección: 70 lugares" in html and "nuevo" in html
    staff_client.post(reverse("panel:avisos_leidos"))
    assert not Aviso.objects.filter(leido__isnull=True).exists()


def test_el_boton_del_panel_corre_el_handler_de_telegram(staff_client):
    a = Aviso.objects.create(texto="Necesita tienda", botones=[[{"text": "Construir igual",
                                                                  "callback_data": "demo:7:construir"}]])
    with mock.patch("apps.bot.handlers.demos.current_app.send_task") as send_task:
        r = staff_client.post(reverse("panel:aviso_boton", args=[a.pk]), {"data": "demo:7:construir"})
    assert r.status_code == 302
    send_task.assert_called_once_with("apps.leads.tasks.construir_demo", args=[7])
    a.refresh_from_db()
    assert "Armando la demo" in a.respuesta and a.leido


def test_un_boton_que_no_es_del_aviso_se_rechaza(staff_client):
    a = Aviso.objects.create(texto="x", botones=[])
    assert staff_client.post(reverse("panel:aviso_boton", args=[a.pk]), {"data": "demo:1:construir"}).status_code == 400


def test_archivo_fuera_de_media_no_se_sirve(staff_client, settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path / "media")
    a = Aviso.objects.create(archivos=[{"path": "/etc/passwd", "name": "x"}])
    assert staff_client.get(reverse("panel:aviso_archivo", args=[a.pk, 0])).status_code == 404


def test_por_defecto_el_puerto_notifier_es_el_panel():
    from core.settings import base

    assert base.JARVIS_PORTS["notifier"] == "apps.bot.notifier.PanelNotifier"
    assert base.AVISOS_TELEGRAM is False
