"""Métricas automáticas del Instagram del estudio (API de Instagram mockeada con respx)."""

import re
from datetime import date, timedelta

import httpx
import pytest
import respx
from django.core.management import call_command
from django.utils import timezone

from apps.estudio.models import PiezaContenido as P
from apps.marketing import instagram_api as ig
from apps.marketing.models import CredencialInstagram, PublicacionIG
from apps.marketing.tasks import sincronizar_metricas_ig

from .conftest import crear_pieza

pytestmark = pytest.mark.django_db

V = "v26.0"
MEDIA_URL = f"{ig.BASE_URL}/{V}/me/media"
REFRESH_URL = f"{ig.BASE_URL}/refresh_access_token"


@pytest.fixture
def token(settings):
    # Login de Instagram (apps viejas): graph.instagram.com, cuenta `me`, token que se renueva.
    settings.INSTAGRAM_LOGIN = "instagram"
    settings.INSTAGRAM_ACCESS_TOKEN = "IGTOKEN-env"
    settings.INSTAGRAM_API_VERSION = V
    settings.INSTAGRAM_METRICAS_DIAS = 90
    return settings


def media(mid, sc, dias=2, producto="FEED", tipo="CAROUSEL_ALBUM", **kw):
    d = {
        "id": mid, "permalink": f"https://www.instagram.com/p/{sc}/", "media_type": tipo,
        "media_product_type": producto, "timestamp": (timezone.now() - timedelta(days=dias)).strftime("%Y-%m-%dT%H:%M:%S+0000"),
        "caption": f"caption {sc}", "like_count": 20, "comments_count": 3,
    }
    d.update(kw)
    return d


def insights(**valores):
    return {"data": [{"name": k, "period": "lifetime", "values": [{"value": v}]} for k, v in valores.items()]}


def mock_api(rx, items, valores=None, refresh_status=200):
    rx.get(url__startswith=REFRESH_URL).mock(
        return_value=httpx.Response(refresh_status, json={"access_token": "IGTOKEN-nuevo", "token_type": "bearer", "expires_in": 5184000})
    )
    rx.get(url__startswith=MEDIA_URL).mock(return_value=httpx.Response(200, json={"data": items}))
    rx.get(url__regex=re.escape(f"{ig.BASE_URL}/{V}/") + r"\d+/insights").mock(
        return_value=httpx.Response(200, json=insights(**(valores or {"reach": 400, "saved": 12, "shares": 9, "views": 800, "total_interactions": 50})))
    )


def test_shortcode_de_links():
    assert ig.shortcode_de("https://www.instagram.com/p/ABC_1-x/?igsh=1") == "ABC_1-x"
    assert ig.shortcode_de("https://instagram.com/estudiobaretta/reel/XYZ/") == "XYZ"
    assert ig.shortcode_de("https://instagram.com/estudiobaretta/") == ""


def test_sincroniza_y_copia_a_la_pieza_por_link(token, rx):
    pieza = crear_pieza(estado="programado", link="https://www.instagram.com/p/AAA/")
    mock_api(rx, [media("1", "AAA"), media("2", "BBB")])
    res = ig.sincronizar()
    assert (res.publicaciones, res.piezas_actualizadas) == (2, 1)
    pieza.refresh_from_db()
    assert (pieza.alcance, pieza.guardados, pieza.compartidos, pieza.likes, pieza.comentarios) == (400, 12, 9, 20, 3)
    assert pieza.estado == "publicado" and pieza.metricas_actualizadas
    assert pieza.consultas is None  # sigue siendo manual
    pub = PublicacionIG.objects.get(ig_id="1")
    assert pub.pieza == pieza and pub.vistas == 800 and pub.shortcode == "AAA"


def test_empareja_por_fecha_si_hay_una_sola_pieza_ese_dia(token, rx):
    hoy = timezone.localdate()
    pieza = crear_pieza(estado="programado", fecha=hoy)
    crear_pieza(idea="Otra", estado="idea", fecha=hoy)  # las ideas no cuentan
    mock_api(rx, [media("1", "CCC", dias=0)])
    ig.sincronizar()
    pieza.refresh_from_db()
    assert pieza.link == "https://www.instagram.com/p/CCC/" and pieza.alcance == 400


def test_dos_piezas_el_mismo_dia_no_adivina(token, rx):
    hoy = timezone.localdate()
    crear_pieza(estado="programado", fecha=hoy)
    crear_pieza(idea="Otra", estado="programado", fecha=hoy)
    mock_api(rx, [media("1", "DDD", dias=0)])
    assert ig.sincronizar().piezas_actualizadas == 0


def test_reels_piden_tiempo_de_visualizacion_y_historias_se_saltean(token, rx):
    mock_api(rx, [media("1", "R1", producto="REELS", tipo="VIDEO"), media("2", "S1", producto="STORY")],
             {"reach": 10, "ig_reels_avg_watch_time": 4200})
    ig.sincronizar()
    pub = PublicacionIG.objects.get()
    assert pub.tiempo_medio_ms == 4200
    pedido = [c.request for c in rx.calls if "/insights" in str(c.request.url)][0]
    assert "ig_reels_avg_watch_time" in str(pedido.url)


def test_insights_fallidos_reintentan_con_las_basicas(token, rx):
    rx.get(url__startswith=REFRESH_URL).mock(return_value=httpx.Response(400, json={"error": {"message": "too new"}}))
    rx.get(url__startswith=MEDIA_URL).mock(return_value=httpx.Response(200, json={"data": [media("1", "E1")]}))
    rx.get(url__regex=r".*/1/insights.*views.*").mock(return_value=httpx.Response(400, json={"error": {"message": "bad metric"}}))
    rx.get(url__regex=r".*/1/insights.*").mock(return_value=httpx.Response(200, json=insights(reach=5, saved=1, shares=0)))
    res = ig.sincronizar()
    assert res.sin_insights == 0 and PublicacionIG.objects.get().alcance == 5


def test_publicaciones_viejas_no_entran(token, rx):
    mock_api(rx, [media("1", "N1", dias=1), media("2", "V1", dias=200)])
    ig.sincronizar()
    assert list(PublicacionIG.objects.values_list("ig_id", flat=True)) == ["1"]


def test_el_token_se_renueva_y_se_guarda_cifrado(token, rx):
    mock_api(rx, [])
    ig.sincronizar()
    cred = CredencialInstagram.objects.get()
    assert "IGTOKEN" not in cred.token_enc and cred.vence > timezone.now() + timedelta(days=50)
    assert ig._token_guardado()[0] == "IGTOKEN-nuevo"
    # la próxima corrida usa el guardado y no renueva (menos de 7 días)
    antes = len(rx.calls)
    ig.sincronizar()
    nuevas = list(rx.calls)[antes:]
    assert nuevas and not any("refresh_access_token" in str(c.request.url) for c in nuevas)
    assert "IGTOKEN-nuevo" in str(rx.calls.last.request.url)


def test_token_nuevo_que_no_se_puede_renovar_se_guarda_igual(token, rx):
    mock_api(rx, [], refresh_status=400)
    ig.sincronizar()
    assert ig._token_guardado()[0] == "IGTOKEN-env"


def test_error_no_filtra_el_token(token, notifier, rx):
    rx.get(url__startswith=REFRESH_URL).mock(return_value=httpx.Response(400))
    rx.get(url__startswith=MEDIA_URL).mock(return_value=httpx.Response(401, json={"error": {"message": "Invalid OAuth access token"}}))
    assert sincronizar_metricas_ig.delay().get() is None
    assert "401" in notifier.last.text and "IGTOKEN" not in notifier.last.text


def test_sin_token_la_tarea_no_hace_nada(settings, notifier):
    settings.INSTAGRAM_ACCESS_TOKEN = ""
    assert sincronizar_metricas_ig.delay().get() is None and notifier.sent == []


def test_resumen_propio_ordena_por_envios_y_guardados(token, rx):
    hace3 = timezone.now() - timedelta(days=3)
    PublicacionIG.objects.create(ig_id="1", fecha=hace3, alcance=100, compartidos=10, guardados=0, caption="buena")
    PublicacionIG.objects.create(ig_id="2", fecha=hace3, alcance=100, compartidos=0, guardados=1, caption="floja")
    r = ig.resumen_propio()
    assert r["publicaciones"] == 2 and r["mejores"][0]["caption"] == "buena"
    assert r["mejores"][0]["envios_y_guardados_cada_100"] == 20.0
    assert r["mejores"][0]["planificada"] is False


def test_resumen_propio_deja_aparte_lo_de_menos_de_48_h(token, rx):
    """Un reel subido hace horas todavía está creciendo: no entra en mejores/peores."""
    PublicacionIG.objects.create(ig_id="1", fecha=timezone.now() - timedelta(days=3), alcance=100, compartidos=1)
    PublicacionIG.objects.create(ig_id="2", fecha=timezone.now() - timedelta(hours=10), alcance=40, caption="reel nuevo")
    r = ig.resumen_propio()
    assert [f["caption"] for f in r["mejores"]] == [""]
    assert r["recientes"][0]["caption"] == "reel nuevo"


def test_las_ideas_reciben_lo_propio_aunque_no_este_planificado(token, rx):
    from apps.marketing import pipeline

    PublicacionIG.objects.create(ig_id="1", fecha=timezone.now() - timedelta(days=5), alcance=200, compartidos=8, caption="Quién lo lleva")
    ctx = pipeline.contexto_ideas(3)
    assert ctx["propio"]["mejores"][0]["caption"] == "Quién lo lleva"


def test_comando_guarda_token_y_sincroniza(settings, rx):
    settings.INSTAGRAM_LOGIN = "instagram"
    settings.INSTAGRAM_ACCESS_TOKEN = ""
    settings.INSTAGRAM_API_VERSION = V
    mock_api(rx, [media("1", "Z1")])
    call_command("metricas_ig", "--token", "IGTOKEN-cmd")
    assert PublicacionIG.objects.count() == 1


# --- login unificado (apps nuevas de Meta) ----------------------------------------------------------

U = f"{ig.BASE_URL_UNIFICADO}/{V}"


@pytest.fixture
def unificado(settings):
    settings.INSTAGRAM_LOGIN = "unificado"
    settings.INSTAGRAM_USER_ID = ""
    settings.INSTAGRAM_ACCESS_TOKEN = "SUAT-env"
    settings.INSTAGRAM_API_VERSION = V
    settings.INSTAGRAM_METRICAS_DIAS = 90
    return settings


def mock_unificado(rx, items, cuentas=({"id": "1784"},)):
    asignadas = rx.get(url__startswith=f"{U}/me/assigned_instagram_accounts").mock(
        return_value=httpx.Response(200, json={"data": list(cuentas)})
    )
    rx.get(url__startswith=f"{U}/1784/media").mock(return_value=httpx.Response(200, json={"data": items}))
    rx.get(url__regex=re.escape(f"{U}/") + r"\d+/insights").mock(
        return_value=httpx.Response(200, json=insights(reach=300, saved=5, shares=4, views=600, total_interactions=30))
    )
    return asignadas


def test_unificado_usa_la_cuenta_asignada_y_no_renueva(unificado, rx):
    crear_pieza(link="https://www.instagram.com/p/U1/")
    mock_unificado(rx, [media("55", "U1")])
    res = ig.sincronizar()
    assert res.publicaciones == 1 and res.piezas_actualizadas == 1
    assert PublicacionIG.objects.get().alcance == 300
    urls = [str(c.request.url) for c in rx.calls]
    assert not any("graph.instagram.com" in u or "refresh" in u for u in urls)
    assert ig._token_guardado()[0] == "SUAT-env"


def test_unificado_con_user_id_fijo_no_pregunta_la_cuenta(unificado, rx):
    unificado.INSTAGRAM_USER_ID = "1784"
    asignadas = mock_unificado(rx, [])
    ig.sincronizar()
    assert not asignadas.called


def test_unificado_sin_cuentas_asignadas_da_error_claro(unificado, rx):
    mock_unificado(rx, [], cuentas=())
    with pytest.raises(ig.InstagramApiError, match="ninguna cuenta"):
        ig.sincronizar()
