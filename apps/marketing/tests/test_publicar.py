"""Publicar en Instagram lo aprobado (API de Meta mockeada con respx). Nada sube sin aprobación."""

import re
from datetime import date, time, timedelta
from urllib.parse import parse_qs

import httpx
import pytest
import respx
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.estudio.models import PiezaContenido
from apps.marketing import pipeline, publicar
from apps.marketing.models import PublicacionProgramada as Prog
from apps.marketing.models import RenderPieza, SlotPublicacion

pytestmark = pytest.mark.django_db
V = "v26.0"
BASE = f"https://graph.facebook.com/{V}"
IG = "17841480543924418"


@pytest.fixture
def ig(settings, tmp_path, notifier):
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.INSTAGRAM_LOGIN = "unificado"
    settings.INSTAGRAM_ACCESS_TOKEN = "TOK"
    settings.INSTAGRAM_USER_ID = IG
    settings.INSTAGRAM_API_VERSION = V
    settings.PUBLIC_BASE_URL = "https://jarvis.example.com"
    settings.IG_PUBLICAR_ACTIVO = True
    return settings


def _render(settings, formato="carrusel", n=3, fecha=None, hora=None, estado=RenderPieza.Estado.LISTO):
    pieza = PiezaContenido.objects.create(idea="5 señales", formato=formato, fecha=fecha, hora=hora,
                                          caption="Caption final #web", estado="borrador")
    r = RenderPieza.objects.create(pieza=pieza, version=1, estado=estado)
    carpeta = settings.MEDIA_ROOT / "marketing" / str(pieza.pk) / "1"
    carpeta.mkdir(parents=True)
    archivos = []
    for i in range(n):
        Image.new("RGBA", (40, 50), (200, 10, 10, 255)).save(carpeta / f"slide-{i + 1}.png")
        archivos.append(f"marketing/{pieza.pk}/1/slide-{i + 1}.png")
    (carpeta / "guion.json").write_text("{}")
    r.archivos = archivos + [f"marketing/{pieza.pk}/1/guion.json"]
    r.save()
    return r


class MetaFalsa:
    """Registra los POST y responde ids correlativos; status_code FINISHED."""

    def __init__(self, rx, estado="FINISHED"):
        self.posts = []
        self.n = 0
        rx.post(url__regex=re.escape(BASE) + r"/\d+/media$").mock(side_effect=self._media)
        rx.post(f"{BASE}/{IG}/media_publish").mock(side_effect=self._publish)
        rx.get(url__regex=re.escape(BASE) + r"/c\d+\?").mock(return_value=httpx.Response(200, json={"status_code": estado}))
        rx.get(url__regex=re.escape(BASE) + r"/m\d+\?").mock(
            return_value=httpx.Response(200, json={"permalink": "https://www.instagram.com/p/ABC123/"}))

    def _media(self, request):
        self.n += 1
        self.posts.append(("media", {k: v[0] for k, v in parse_qs(request.content.decode()).items()}))
        return httpx.Response(200, json={"id": f"c{self.n}"})

    def _publish(self, request):
        datos = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        self.posts.append(("publish", datos))
        return httpx.Response(200, json={"id": f"m{datos['creation_id'][1:]}"})


def _sin_espera():
    return publicar.Publicador(esperar=lambda s: None)


def test_sin_aprobacion_no_hay_nada_programado(ig):
    _render(ig, fecha=timezone.localdate())
    assert Prog.objects.count() == 0
    assert publicar.publicar_pendientes() == 0


def test_aprobar_programa_a_la_hora_del_plan_y_rechazar_cancela(ig):
    r = _render(ig, fecha=date(2026, 12, 10), hora=time(12, 30))
    pipeline.aprobar(r)
    prog = Prog.objects.get()
    assert timezone.localtime(prog.cuando).strftime("%Y-%m-%d %H:%M") == "2026-12-10 12:30"
    pipeline.rechazar(RenderPieza.objects.get(pk=r.pk), "no me gusta")
    prog.refresh_from_db()
    assert prog.estado == Prog.Estado.CANCELADA


def test_sin_fecha_espera_el_boton(ig):
    pipeline.aprobar(_render(ig))
    prog = Prog.objects.get()
    assert prog.cuando is None
    assert publicar.publicar_pendientes() == 0


@respx.mock
def test_carrusel_sube_hijos_carrusel_y_publica(ig, notifier):
    r = _render(ig, fecha=timezone.localdate() - timedelta(days=1), hora=time(9, 0))
    SlotPublicacion.objects.create(semana=date(2026, 12, 7), fecha=date(2026, 12, 7), hora=time(9, 0),
                                   formato="carrusel", pieza=r.pieza, estado="listo")
    pipeline.aprobar(r)
    meta = MetaFalsa(respx)
    prog = publicar.publicar(Prog.objects.get().pk, _sin_espera())
    assert prog.estado == Prog.Estado.PUBLICADA and prog.permalink.endswith("/p/ABC123/")
    medias = [d for k, d in meta.posts if k == "media"]
    assert [d.get("is_carousel_item") for d in medias[:3]] == ["true"] * 3
    assert all("/ig/m/" in d["image_url"] and d["image_url"].startswith("https://jarvis.example.com") for d in medias[:3])
    assert medias[3]["media_type"] == "CAROUSEL" and medias[3]["children"] == "c1,c2,c3"
    assert medias[3]["caption"] == "Caption final #web"
    assert [d["creation_id"] for k, d in meta.posts if k == "publish"] == ["c4"]
    r.pieza.refresh_from_db()
    assert r.pieza.estado == "publicado" and r.pieza.link.endswith("/p/ABC123/")
    assert SlotPublicacion.objects.get().estado == "publicado"
    assert "Subí a Instagram" in notifier.sent[-1].text


@respx.mock
def test_historia_publica_cada_pantalla_como_story(ig):
    r = _render(ig, formato="historia", n=2)
    pipeline.aprobar(r)
    meta = MetaFalsa(respx)
    prog = publicar.publicar(Prog.objects.get().pk, _sin_espera())
    assert prog.estado == Prog.Estado.PUBLICADA
    medias = [d for k, d in meta.posts if k == "media"]
    assert [d["media_type"] for d in medias] == ["STORIES", "STORIES"]
    assert "caption" not in medias[0]
    assert len([1 for k, _ in meta.posts if k == "publish"]) == 2


@respx.mock
def test_error_de_meta_queda_en_error_y_no_reintenta_solo(ig):
    r = _render(ig, fecha=timezone.localdate() - timedelta(days=1))
    pipeline.aprobar(r)
    respx.post(url__regex=re.escape(BASE) + r"/\d+/media$").mock(
        return_value=httpx.Response(403, json={"error": {"message": "Application does not have permission"}}))
    assert publicar.publicar_pendientes() == 0
    prog = Prog.objects.get()
    assert prog.estado == Prog.Estado.ERROR and "permission" in prog.error
    assert publicar.publicar_pendientes() == 0
    assert Prog.objects.get().intentos == 1


@respx.mock
def test_contenedor_que_falla_en_meta(ig):
    pipeline.aprobar(_render(ig, n=1))
    MetaFalsa(respx, estado="ERROR")
    prog = publicar.publicar(Prog.objects.get().pk, _sin_espera())
    assert prog.estado == Prog.Estado.ERROR and "ERROR" in prog.error


def test_apagado_no_sube_nada(ig):
    ig.IG_PUBLICAR_ACTIVO = False
    pipeline.aprobar(_render(ig, fecha=timezone.localdate() - timedelta(days=1)))
    with respx.mock(assert_all_called=False) as rx:
        rx.route().mock(side_effect=AssertionError("no debería llamar a Meta"))
        assert publicar.publicar_pendientes() == 0
    assert Prog.objects.get().estado == Prog.Estado.PROGRAMADA


def test_trabada_en_publicando_pasa_a_error(ig):
    pipeline.aprobar(_render(ig))
    Prog.objects.update(estado=Prog.Estado.PUBLICANDO)
    Prog.objects.update(actualizado=timezone.now() - timedelta(hours=1))
    publicar.publicar_pendientes()
    assert Prog.objects.get().estado == Prog.Estado.ERROR


def test_url_publica_sirve_jpeg_firmado(ig, client):
    r = _render(ig, n=1)
    url = publicar.url_publica(r, "slide-1.png")
    path = url.replace("https://jarvis.example.com", "")
    resp = client.get(path)
    assert resp.status_code == 200 and resp["Content-Type"] == "image/jpeg"
    assert b"".join(resp.streaming_content)[:2] == b"\xff\xd8"
    assert client.get(path[:-3] + "xyz").status_code == 404  # firma rota
    falsa = reverse("ig_media", args=[publicar.firmar(r.pieza_id, 1, "guion.json")])
    assert client.get(falsa).status_code == 404  # solo imágenes/videos
    escapa = reverse("ig_media", args=[publicar.firmar(r.pieza_id, 1, "../../x.png")])
    assert client.get(escapa).status_code == 404


def test_firma_vencida(ig, client, monkeypatch):
    r = _render(ig, n=1)
    path = reverse("ig_media", args=[publicar.firmar(r.pieza_id, 1, "slide-1.png")])
    monkeypatch.setattr(publicar, "FIRMA_VALIDA", timedelta(seconds=-1))
    assert client.get(path).status_code == 404


def test_version_nueva_cancela_la_anterior(ig):
    r1 = _render(ig)
    pipeline.aprobar(r1)
    r2 = RenderPieza.objects.create(pieza=r1.pieza, version=2, estado="listo", archivos=r1.archivos)
    pipeline.aprobar(r2)
    estados = dict(Prog.objects.values_list("render__version", "estado"))
    assert estados == {1: "cancelada", 2: "programada"}
