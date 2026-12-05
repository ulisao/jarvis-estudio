"""T4: ficha de la pieza: hora, marcar publicada, estado de envío y reenviar a Telegram."""

from datetime import date, datetime, time, timezone

import pytest
from django.urls import reverse

from apps.estudio.models import PiezaContenido
from core.contracts import registry
from core.contracts.fakes import FakeNotifier

pytestmark = pytest.mark.django_db
LINK = "https://www.instagram.com/p/ABC123/"


def pieza(**kw):
    datos = dict(idea="Carrusel", estado="programado", fecha=date(2026, 11, 10), caption="cap")
    datos.update(kw)
    return PiezaContenido.objects.create(**datos)


def test_ficha_edita_hora(staff_client):
    p = pieza()
    r = staff_client.post(
        reverse("panel:pieza_detalle", args=[p.pk]),
        {"idea": "Carrusel", "estado": "programado", "fecha": "2026-11-10", "hora": "18:45"},
    )
    assert r.status_code == 302
    p.refresh_from_db()
    assert p.hora == time(18, 45)


def test_ficha_muestra_estado_de_envio_y_formularios(staff_client):
    p = pieza(enviada_telegram=datetime(2026, 11, 10, 22, 5, tzinfo=timezone.utc))
    html = staff_client.get(reverse("panel:pieza_detalle", args=[p.pk])).content.decode()
    assert "Enviada a Telegram 10/11/2026 19:05" in html
    assert reverse("panel:pieza_publicada", args=[p.pk]) in html
    assert reverse("panel:pieza_reenviar", args=[p.pk]) in html
    assert "Marcar publicada" in html and "Reenviar a Telegram" in html


def test_ficha_sin_envio(staff_client):
    html = staff_client.get(reverse("panel:pieza_detalle", args=[pieza().pk])).content.decode()
    assert "Todavía no se envió a Telegram" in html


def test_marcar_publicada_guarda_estado_y_link(staff_client):
    p = pieza()
    r = staff_client.post(reverse("panel:pieza_publicada", args=[p.pk]), {"link": LINK})
    assert r.status_code == 302
    p.refresh_from_db()
    assert (p.estado, p.link, p.fecha) == ("publicado", LINK, date(2026, 11, 10))


@pytest.mark.parametrize("link", ["", "no-es-url"])
def test_marcar_publicada_link_invalido_no_cambia(staff_client, link):
    p = pieza()
    r = staff_client.post(reverse("panel:pieza_publicada", args=[p.pk]), {"link": link})
    assert r.status_code == 400
    p.refresh_from_db()
    assert (p.estado, p.link) == ("programado", "")


def test_marcar_publicada_requiere_staff(user_client):
    p = pieza()
    assert user_client.post(reverse("panel:pieza_publicada", args=[p.pk]), {"link": LINK}).status_code == 302
    p.refresh_from_db()
    assert p.estado == "programado"


def test_marcar_publicada_solo_post(staff_client):
    p = pieza()
    assert staff_client.get(reverse("panel:pieza_publicada", args=[p.pk])).status_code == 405


def test_reenviar_manda_ahora_y_marca(staff_client, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    p = pieza()
    fake = FakeNotifier()
    with registry.override("notifier", fake):
        r = staff_client.post(reverse("panel:pieza_reenviar", args=[p.pk]))
    assert r.status_code == 302
    assert any("Toca publicar" in m.text for m in fake.sent)
    p.refresh_from_db()
    assert p.enviada_telegram is not None


def test_reenviar_solo_post(staff_client):
    assert staff_client.get(reverse("panel:pieza_reenviar", args=[pieza().pk])).status_code == 405


def test_reenviar_requiere_staff(user_client):
    p = pieza()
    fake = FakeNotifier()
    with registry.override("notifier", fake):
        user_client.post(reverse("panel:pieza_reenviar", args=[p.pk]))
    assert fake.sent == []
