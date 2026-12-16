"""Panel: conectar TikTok y ver los envíos a la bandeja (la lógica se prueba en apps/marketing)."""

from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx
from django.urls import reverse
from django.utils import timezone

from apps.marketing import tiktok
from apps.marketing.models import CredencialTikTok

pytestmark = pytest.mark.django_db


@pytest.fixture
def tt(settings):
    settings.TIKTOK_CLIENT_KEY = "ck"
    settings.TIKTOK_CLIENT_SECRET = "cs"
    settings.PANEL_BASE_URL = "https://panel.example.com"
    settings.TIKTOK_REDIRECT_URI = ""
    return settings


def test_semana_muestra_boton_conectar(staff_client, tt):
    html = staff_client.get(reverse("panel:marketing")).content.decode()
    assert "Conectar TikTok" in html


def test_semana_sin_claves_pide_el_env(staff_client, settings):
    settings.TIKTOK_CLIENT_KEY = ""
    html = staff_client.get(reverse("panel:marketing")).content.decode()
    assert "TIKTOK_CLIENT_KEY" in html


def test_conectar_redirige_a_tiktok_con_state(staff_client, tt):
    resp = staff_client.get(reverse("panel:tiktok_conectar"))
    url = urlparse(resp["Location"])
    q = parse_qs(url.query)
    assert url.netloc == "www.tiktok.com" and q["client_key"] == ["ck"]
    assert q["scope"] == ["user.info.basic,video.upload"]
    assert q["redirect_uri"] == ["https://panel.example.com/panel/marketing/tiktok/volver/"]
    assert staff_client.session["tiktok_state"] == q["state"][0]


def test_volver_con_state_distinto_es_400(staff_client, tt):
    staff_client.get(reverse("panel:tiktok_conectar"))
    resp = staff_client.get(reverse("panel:tiktok_volver"), {"state": "otro", "code": "c"})
    assert resp.status_code == 400


@respx.mock
def test_volver_guarda_la_conexion(staff_client, tt):
    respx.post("https://open.tiktokapis.com/v2/oauth/token/").mock(return_value=httpx.Response(200, json={
        "access_token": "A", "refresh_token": "R", "expires_in": 7200, "refresh_expires_in": 15552000,
        "open_id": "oid", "scope": "user.info.basic,video.upload"}))
    respx.get(url__startswith="https://open.tiktokapis.com/v2/user/info/").mock(return_value=httpx.Response(
        200, json={"data": {"user": {"display_name": "Estudio Baretta"}}, "error": {"code": "ok"}}))
    staff_client.get(reverse("panel:tiktok_conectar"))
    state = staff_client.session["tiktok_state"]
    resp = staff_client.get(reverse("panel:tiktok_volver"), {"state": state, "code": "c"})
    assert resp.status_code == 302 and CredencialTikTok.objects.get().nombre == "Estudio Baretta"
    html = staff_client.get(reverse("panel:marketing")).content.decode()
    assert "Estudio Baretta" in html and "Desconectar" in html


def test_desconectar_borra_la_conexion(staff_client, tt):
    ahora = timezone.now()
    CredencialTikTok.objects.create(pk=1, access_enc=tiktok._cifrar("A"), refresh_enc=tiktok._cifrar("R"),
                                    vence_access=ahora + timedelta(hours=1), vence_refresh=ahora + timedelta(days=9))
    staff_client.post(reverse("panel:tiktok_desconectar"))
    assert not CredencialTikTok.objects.exists()


def test_solo_staff(user_client, tt):
    assert user_client.get(reverse("panel:tiktok_conectar")).status_code == 302
    assert not user_client.get(reverse("panel:tiktok_conectar"))["Location"].startswith("https://www.tiktok.com")
