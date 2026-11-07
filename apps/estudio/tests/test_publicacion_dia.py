"""S3/T4: la publicación del día llega a Telegram a la hora programada."""

from datetime import date, time

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from freezegun import freeze_time

from apps.archivos import servicios
from apps.estudio import tasks
from apps.estudio.models import PiezaContenido
from core.contracts import registry
from core.contracts.fakes import FakeNotifier

pytestmark = pytest.mark.django_db

# 10/11/2026 19:30 en Córdoba (UTC-3)
A_LAS_1930 = "2026-11-10 22:30:00"
A_LAS_1859 = "2026-11-10 21:59:00"
HOY = date(2026, 11, 10)


@pytest.fixture(autouse=True)
def _entorno(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.PUBLICACION_HORA_DEFAULT = "19:00"
    settings.PUBLICACION_AVISOS_ACTIVO = True


@pytest.fixture
def notifier():
    fake = FakeNotifier()
    with registry.override("notifier", fake):
        yield fake


def pieza(**kw):
    datos = dict(idea="Carrusel de precios", estado="programado", formato="carrusel", fecha=HOY)
    datos.update(kw)
    return PiezaContenido.objects.create(**datos)


def adjuntar(p, nombre, contenido=b"x" * 10, tamano=None):
    a = servicios.crear_adjunto(p, SimpleUploadedFile(nombre, contenido))
    if tamano is not None:
        a.tamano = tamano
        a.save(update_fields=["tamano"])
    return a


def textos(n):
    return [m.text for m in n.sent]


@freeze_time(A_LAS_1930)
def test_manda_header_archivos_y_caption_con_botones(notifier):
    p = pieza(caption="Texto *final* para pegar")
    adjuntar(p, "uno.png")
    adjuntar(p, "dos.png")
    assert tasks.enviar_publicaciones_del_dia() == 1
    header, media, caption = notifier.sent
    assert header.text == "📲 Toca publicar: Carrusel de precios (carrusel)"
    assert [i.name for i in media.media] == ["uno.png", "dos.png"]
    assert [i.kind for i in media.media] == ["photo", "photo"]
    assert "Texto *final* para pegar" in caption.text
    assert caption.text.startswith("```")  # monoespaciado: mantener apretado copia todo
    botones = [b.callback_data for fila in caption.buttons for b in fila]
    assert botones == [f"pub:ok:{p.pk}", f"pub:man:{p.pk}"]
    assert [b.text for fila in caption.buttons for b in fila] == ["✅ Publicada", "⏰ Mañana"]
    p.refresh_from_db()
    assert p.enviada_telegram is not None


@freeze_time(A_LAS_1859)
def test_no_manda_antes_de_la_hora_default(notifier):
    p = pieza(caption="hola")
    assert tasks.enviar_publicaciones_del_dia() == 0
    assert notifier.sent == []
    p.refresh_from_db()
    assert p.enviada_telegram is None


@freeze_time(A_LAS_1859)
def test_usa_la_hora_de_la_pieza(notifier):
    pieza(caption="hola", hora=time(18, 30))
    assert tasks.enviar_publicaciones_del_dia() == 1


@freeze_time(A_LAS_1930)
def test_hora_de_la_pieza_futura_no_manda(notifier):
    pieza(caption="hola", hora=time(20, 0))
    assert tasks.enviar_publicaciones_del_dia() == 0
    assert notifier.sent == []


@freeze_time(A_LAS_1930)
def test_no_se_manda_dos_veces(notifier):
    pieza(caption="hola")
    assert tasks.enviar_publicaciones_del_dia() == 1
    cantidad = len(notifier.sent)
    assert tasks.enviar_publicaciones_del_dia() == 0
    assert len(notifier.sent) == cantidad


@freeze_time(A_LAS_1930)
def test_ignora_otros_estados_y_fechas(notifier):
    pieza(caption="a", estado="borrador")
    pieza(caption="b", estado="publicado")
    pieza(caption="c", fecha=date(2026, 11, 11))
    pieza(caption="d", fecha=date(2026, 11, 9))
    pieza(caption="e", fecha=None)
    assert tasks.enviar_publicaciones_del_dia() == 0
    assert notifier.sent == []


@freeze_time("2026-11-11 01:30:00")  # 10/11 22:30 en Córdoba, ya es 11/11 en UTC
def test_el_dia_es_el_de_cordoba(notifier):
    pieza(caption="hola")
    assert tasks.enviar_publicaciones_del_dia() == 1


@freeze_time(A_LAS_1930)
def test_apagado_por_setting(notifier, settings):
    settings.PUBLICACION_AVISOS_ACTIVO = False
    p = pieza(caption="hola")
    assert tasks.enviar_publicaciones_del_dia() == 0
    assert notifier.sent == []
    p.refresh_from_db()
    assert p.enviada_telegram is None


@freeze_time(A_LAS_1930)
def test_sin_archivos_ni_caption_va_un_solo_recordatorio(notifier):
    a = pieza(idea="Reel del lunes", formato="reel")
    b = pieza(idea="Historia suelta", formato="historia")
    assert tasks.enviar_publicaciones_del_dia() == 2
    (msg,) = notifier.sent
    assert "Reel del lunes" in msg.text and "Historia suelta" in msg.text
    assert f"#{a.pk}" in msg.text and f"#{b.pk}" in msg.text
    a.refresh_from_db()
    assert a.enviada_telegram is not None
    assert tasks.enviar_publicaciones_del_dia() == 0
    assert len(notifier.sent) == 1


@freeze_time(A_LAS_1930)
def test_archivo_pesado_se_saltea_con_nota(notifier):
    p = pieza(caption="hola")
    adjuntar(p, "chica.png")
    adjuntar(p, "enorme.png", tamano=11 * 1024 * 1024)  # foto > 10 MB
    adjuntar(p, "video-gigante.mp4", tamano=51 * 1024 * 1024)  # > 50 MB
    tasks.enviar_publicaciones_del_dia()
    media = [m for m in notifier.sent if m.media]
    assert [i.name for m in media for i in m.media] == ["chica.png"]
    nota = next(m.text for m in notifier.sent if "enorme.png" in m.text)
    assert "video-gigante.mp4" in nota and "no los mando" in nota.lower()


@freeze_time(A_LAS_1930)
def test_tipos_video_y_documento(notifier):
    p = pieza(caption="hola")
    adjuntar(p, "a.mp4")
    adjuntar(p, "b.pdf")
    tasks.enviar_publicaciones_del_dia()
    kinds = [(i.name, i.kind) for m in notifier.sent if m.media for i in m.media]
    assert kinds == [("a.mp4", "video"), ("b.pdf", "document")]


@freeze_time(A_LAS_1930)
def test_solo_archivos_sin_caption_igual_manda_botones(notifier):
    p = pieza()
    adjuntar(p, "uno.png")
    assert tasks.enviar_publicaciones_del_dia() == 1
    ultimo = notifier.sent[-1]
    assert [b.callback_data for f in ultimo.buttons for b in f] == [f"pub:ok:{p.pk}", f"pub:man:{p.pk}"]


@freeze_time(A_LAS_1930)
def test_si_falla_el_envio_queda_para_reintentar(notifier):
    p = pieza(caption="hola")

    def roto(*a, **k):
        raise RuntimeError("telegram caído")

    notifier.send = roto
    assert tasks.enviar_publicaciones_del_dia() == 0
    p.refresh_from_db()
    assert p.enviada_telegram is None


@freeze_time(A_LAS_1930)
def test_enviar_pieza_ahora_ignora_estado_hora_y_marca(notifier):
    p = pieza(caption="hola", estado="borrador", fecha=None, hora=time(23, 0))
    assert tasks.enviar_pieza_ahora(p.pk) is True
    assert notifier.sent
    p.refresh_from_db()
    assert p.enviada_telegram is not None
    assert tasks.enviar_pieza_ahora(999999) is False


def test_hora_y_enviada_por_defecto_son_null():
    p = pieza()
    p.refresh_from_db()
    assert p.hora is None and p.enviada_telegram is None


def test_beat_cada_15_minutos():
    from django.conf import settings

    entrada = settings.CELERY_BEAT_SCHEDULE["publicaciones_del_dia"]
    assert entrada["task"] == "apps.estudio.tasks.enviar_publicaciones_del_dia"
    assert entrada["schedule"]._orig_minute == "*/15"
