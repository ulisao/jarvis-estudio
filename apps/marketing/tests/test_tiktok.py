"""TikTok en modo borrador (API de TikTok mockeada con respx). Nada se manda sin aprobación."""

import json
from datetime import time, timedelta

import httpx
import pytest
import respx
from django.utils import timezone
from PIL import Image

from apps.estudio.models import PiezaContenido
from apps.marketing import pipeline, tiktok
from apps.marketing.models import CredencialTikTok, EnvioTikTok, RenderPieza
from apps.marketing.models import PublicacionProgramada as Prog

pytestmark = pytest.mark.django_db
API = "https://open.tiktokapis.com"
E = EnvioTikTok.Estado


@pytest.fixture
def tt(settings, tmp_path, notifier):
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.PUBLIC_BASE_URL = "https://jarvis.example.com"
    settings.TIKTOK_CLIENT_KEY = "ck"
    settings.TIKTOK_CLIENT_SECRET = "cs"
    settings.TIKTOK_ACTIVO = True
    settings.IG_PUBLICAR_ACTIVO = False
    return settings


def _conectar(vence_access=timedelta(hours=2)):
    ahora = timezone.now()
    return CredencialTikTok.objects.create(
        pk=1, access_enc=tiktok._cifrar("ACC"), refresh_enc=tiktok._cifrar("REF"), open_id="oid", nombre="estudio",
        vence_access=ahora + vence_access, vence_refresh=ahora + timedelta(days=180))


def _render(settings, formato="carrusel", n=3, video_bytes=0, hace=timedelta(minutes=10)):
    cuando = timezone.localtime() - hace
    pieza = PiezaContenido.objects.create(idea="5 señales", formato=formato, fecha=cuando.date(),
                                          hora=time(cuando.hour, cuando.minute),
                                          caption="Tu web pierde clientes\n#web #pymes", estado="borrador")
    r = RenderPieza.objects.create(pieza=pieza, version=1, estado=RenderPieza.Estado.LISTO)
    carpeta = settings.MEDIA_ROOT / "marketing" / str(pieza.pk) / "1"
    carpeta.mkdir(parents=True)
    archivos = []
    if video_bytes:
        (carpeta / "reel.mp4").write_bytes(b"v" * video_bytes)
        archivos.append(f"marketing/{pieza.pk}/1/reel.mp4")
    for i in range(n):
        Image.new("RGB", (40, 50), (200, 10, 10)).save(carpeta / f"slide-{i + 1}.png")
        archivos.append(f"marketing/{pieza.pk}/1/slide-{i + 1}.png")
    r.archivos = archivos
    r.save()
    return r


def _estado(rx, status="SEND_TO_USER_INBOX", fail=""):
    return rx.post(f"{API}/v2/post/publish/status/fetch/").mock(
        return_value=httpx.Response(200, json={"data": {"status": status, "fail_reason": fail}, "error": {"code": "ok"}}))


def test_sin_aprobar_o_sin_conectar_no_manda_nada(tt):
    r = _render(tt)
    assert tiktok.enviar_pendientes() == 0  # sin aprobar
    pipeline.aprobar(r)
    assert tiktok.enviar_pendientes() == 0  # sin conectar
    assert EnvioTikTok.objects.count() == 0


@respx.mock
def test_carrusel_va_como_fotos_con_caption_y_urls_firmadas(tt, notifier):
    _conectar()
    pipeline.aprobar(_render(tt))
    init = respx.post(f"{API}/v2/post/publish/content/init/").mock(
        return_value=httpx.Response(200, json={"data": {"publish_id": "p_fotos"}, "error": {"code": "ok"}}))
    _estado(respx)
    assert tiktok.enviar_pendientes() == 1
    cuerpo = json.loads(init.calls[0].request.content)
    assert init.calls[0].request.headers["Authorization"] == "Bearer ACC"
    assert cuerpo["post_mode"] == "MEDIA_UPLOAD" and cuerpo["media_type"] == "PHOTO"
    assert cuerpo["post_info"]["title"] == "Tu web pierde clientes"
    assert "#pymes" in cuerpo["post_info"]["description"]
    fotos = cuerpo["source_info"]["photo_images"]
    assert len(fotos) == 3 and all(u.startswith("https://jarvis.example.com/ig/m/") for u in fotos)
    envio = EnvioTikTok.objects.get()
    assert envio.publish_id == "p_fotos" and envio.estado == E.EN_BANDEJA
    assert "tocá Publicar" in notifier.sent[-1].text
    assert tiktok.enviar_pendientes() == 0  # no se manda dos veces


@respx.mock
def test_reel_sube_el_video_por_partes_y_avisa_la_caption(tt, notifier, monkeypatch):
    monkeypatch.setattr(tiktok, "PARTE_MAX", 1000)
    monkeypatch.setattr(tiktok, "PARTE", 400)
    _conectar()
    pipeline.aprobar(_render(tt, formato="reel", n=1, video_bytes=1000))
    init = respx.post(f"{API}/v2/post/publish/inbox/video/init/").mock(return_value=httpx.Response(
        200, json={"data": {"publish_id": "p_vid", "upload_url": "https://upload.tiktok.test/x?t=1"}, "error": {"code": "ok"}}))
    put = respx.put("https://upload.tiktok.test/x?t=1").mock(return_value=httpx.Response(201))
    _estado(respx, "PROCESSING_UPLOAD")
    # 1000 bytes entra entero
    assert tiktok.enviar_pendientes() == 1
    assert json.loads(init.calls[0].request.content)["source_info"] == {
        "source": "FILE_UPLOAD", "video_size": 1000, "chunk_size": 1000, "total_chunk_count": 1}
    assert put.calls[0].request.headers["Content-Range"] == "bytes 0-999/1000"
    assert EnvioTikTok.objects.get().tipo == "video"
    assert "pegala vos" in notifier.sent[-1].text and "#pymes" in notifier.sent[-1].text


def test_partes_la_ultima_se_lleva_el_resto(monkeypatch):
    monkeypatch.setattr(tiktok, "PARTE_MAX", 1000)
    monkeypatch.setattr(tiktok, "PARTE", 400)
    assert tiktok._partes(1000) == (1000, 1)
    assert tiktok._partes(1900) == (400, 4)  # 400+400+400+700


@respx.mock
def test_video_grande_va_en_varias_partes(tt, monkeypatch):
    monkeypatch.setattr(tiktok, "PARTE_MAX", 1000)
    monkeypatch.setattr(tiktok, "PARTE", 400)
    _conectar()
    r = _render(tt, formato="reel", n=0, video_bytes=1900)
    respx.post(f"{API}/v2/post/publish/inbox/video/init/").mock(return_value=httpx.Response(
        200, json={"data": {"publish_id": "p", "upload_url": "https://upload.tiktok.test/y"}, "error": {"code": "ok"}}))
    put = respx.put("https://upload.tiktok.test/y").mock(return_value=httpx.Response(201))
    tiktok.subir_video(tiktok.Cliente(), tt.MEDIA_ROOT / r.archivos[0])
    rangos = [c.request.headers["Content-Range"] for c in put.calls]
    assert rangos == ["bytes 0-399/1900", "bytes 400-799/1900", "bytes 800-1199/1900", "bytes 1200-1899/1900"]


@respx.mock
def test_historias_no_van(tt):
    _conectar()
    pipeline.aprobar(_render(tt, formato="historia"))
    assert tiktok.enviar_pendientes() == 0
    assert EnvioTikTok.objects.count() == 0


@respx.mock
def test_programadas_viejas_no_se_mandan(tt):
    _conectar()
    pipeline.aprobar(_render(tt, hace=timedelta(days=5)))
    assert tiktok.enviar_pendientes() == 0


def test_cancelada_no_se_manda(tt):
    _conectar()
    r = _render(tt)
    pipeline.aprobar(r)
    Prog.objects.update(estado=Prog.Estado.CANCELADA)
    assert tiktok.enviar_pendientes() == 0


@respx.mock
def test_error_de_tiktok_queda_para_reintentar(tt, notifier):
    _conectar()
    pipeline.aprobar(_render(tt))
    init = respx.post(f"{API}/v2/post/publish/content/init/").mock(return_value=httpx.Response(
        403, json={"data": {}, "error": {"code": "url_ownership_unverified", "message": "x"}}))
    assert tiktok.enviar_pendientes() == 0
    envio = EnvioTikTok.objects.get()
    assert envio.estado == E.ERROR and "verificar el dominio" in envio.error
    assert "No pude mandar a TikTok" in notifier.sent[-1].text
    init.mock(return_value=httpx.Response(200, json={"data": {"publish_id": "p2"}, "error": {"code": "ok"}}))
    tiktok.reintentar(envio)  # Celery eager: lo manda ya
    envio.refresh_from_db()
    assert envio.publish_id == "p2" and envio.estado == E.ENVIANDO and envio.intentos == 2


@respx.mock
def test_estado_publicado_y_fallido(tt, notifier):
    _conectar()
    pipeline.aprobar(_render(tt))
    prog_ok = Prog.objects.get()
    envio = EnvioTikTok.objects.create(publicacion=prog_ok, tipo="fotos", estado=E.EN_BANDEJA, publish_id="p1")
    ruta = _estado(respx, "PUBLISH_COMPLETE")
    assert tiktok.actualizar_estados() == 1
    envio.refresh_from_db()
    assert envio.estado == E.PUBLICADO
    envio.estado = E.EN_BANDEJA
    envio.save()
    ruta.mock(return_value=httpx.Response(200, json={"data": {"status": "FAILED", "fail_reason": "picture_size_check_failed"},
                                                     "error": {"code": "ok"}}))
    tiktok.actualizar_estados()
    envio.refresh_from_db()
    assert envio.estado == E.ERROR and "tamaño de las fotos" in envio.error


@respx.mock
def test_token_vencido_se_renueva_y_guarda_el_refresh_nuevo(tt):
    _conectar(vence_access=timedelta(minutes=1))
    token = respx.post(f"{API}/v2/oauth/token/").mock(return_value=httpx.Response(200, json={
        "access_token": "ACC2", "refresh_token": "REF2", "expires_in": 7200, "refresh_expires_in": 15552000,
        "open_id": "oid", "scope": "user.info.basic,video.upload"}))
    assert tiktok.token_vigente() == "ACC2"
    form = dict(x.split("=") for x in token.calls[0].request.content.decode().split("&"))
    assert form["grant_type"] == "refresh_token" and form["refresh_token"] == "REF" and form["client_secret"] == "cs"
    cred = CredencialTikTok.objects.get()
    assert tiktok._descifrar(cred.refresh_enc) == "REF2" and cred.nombre == "estudio"
    assert "ACC2" not in cred.access_enc  # cifrado


@respx.mock
def test_conectar_canjea_el_codigo_y_lee_el_nombre(tt):
    respx.post(f"{API}/v2/oauth/token/").mock(return_value=httpx.Response(200, json={
        "access_token": "A", "refresh_token": "R", "expires_in": 7200, "refresh_expires_in": 15552000,
        "open_id": "oid", "scope": "user.info.basic,video.upload"}))
    respx.get(url__startswith=f"{API}/v2/user/info/").mock(return_value=httpx.Response(
        200, json={"data": {"user": {"display_name": "Estudio Baretta"}}, "error": {"code": "ok"}}))
    cred = tiktok.conectar("CODE", "https://panel.example.com/panel/marketing/tiktok/volver/")
    assert cred.nombre == "Estudio Baretta" and tiktok.conectado()


@respx.mock
def test_conectar_sin_permiso_de_subida_falla(tt):
    respx.post(f"{API}/v2/oauth/token/").mock(return_value=httpx.Response(200, json={
        "access_token": "A", "refresh_token": "R", "expires_in": 7200, "refresh_expires_in": 100,
        "open_id": "oid", "scope": "user.info.basic"}))
    with pytest.raises(tiktok.TikTokError, match="video.upload"):
        tiktok.conectar("CODE", "https://x/")
    assert not CredencialTikTok.objects.exists()


def test_activo_necesita_flag_claves_y_conexion(tt):
    assert not tiktok.activo()
    _conectar()
    assert tiktok.activo()
    tt.TIKTOK_ACTIVO = False
    assert not tiktok.activo()
