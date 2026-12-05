"""T4: botones Publicada/Mañana y comandos /publicada, /metricas, /publicadas."""

from datetime import date, datetime, timezone

import pytest
from freezegun import freeze_time

from apps.bot.router import router
from apps.bot.testing import FakeOwnerBot, callback_update, command_update
from apps.estudio.models import PiezaContenido

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("tg_settings")]

LINK = "https://www.instagram.com/p/ABC123/"


@pytest.fixture
def bot():
    return FakeOwnerBot()


def pieza(**kw):
    datos = dict(idea="Carrusel de precios", estado="programado", fecha=date(2026, 11, 10))
    datos.update(kw)
    return PiezaContenido.objects.create(**datos)


def cmd(bot, texto):
    router.dispatch(command_update(texto), bot=bot)
    return bot.sent[-1]["text"]


def boton(bot, data):
    router.dispatch(callback_update(data, text="caption"), bot=bot)


def test_help_lista_comandos_nuevos(bot):
    texto = cmd(bot, "/help")
    for c in ("/publicada ", "/publicadas", "/metricas"):
        assert c in texto


def test_boton_publicada_marca_publicado_y_pide_link(bot):
    p = pieza(enviada_telegram=datetime(2026, 11, 10, 22, 0, tzinfo=timezone.utc))
    boton(bot, f"pub:ok:{p.pk}")
    p.refresh_from_db()
    assert p.estado == "publicado"
    assert p.fecha == date(2026, 11, 10)
    assert f"/publicada {p.pk} <link>" in bot.sent[-1]["text"]
    assert bot.edited and bot.edited[-1]["buttons"] is None  # no se puede tocar dos veces


def test_boton_publicada_pieza_inexistente(bot):
    boton(bot, "pub:ok:99999")
    assert "No encontré" in bot.sent[-1]["text"]


def test_boton_manana_mueve_fecha_y_rearma_el_aviso(bot):
    enviada = datetime(2026, 11, 10, 22, 0, tzinfo=timezone.utc)
    p = pieza(enviada_telegram=enviada, caption="c", texto="t")
    boton(bot, f"pub:man:{p.pk}")
    p.refresh_from_db()
    assert p.fecha == date(2026, 11, 11)
    assert p.estado == "programado"
    assert p.enviada_telegram is None  # mañana se vuelve a mandar
    assert (p.caption, p.texto) == ("c", "t")
    assert "11/11" in bot.sent[-1]["text"]


def test_boton_manana_no_toca_una_publicada(bot):
    p = pieza(estado="publicado")
    boton(bot, f"pub:man:{p.pk}")
    p.refresh_from_db()
    assert p.fecha == date(2026, 11, 10)


def test_publicada_guarda_link(bot):
    p = pieza()
    texto = cmd(bot, f"/publicada {p.pk} {LINK}")
    p.refresh_from_db()
    assert (p.estado, p.link) == ("publicado", LINK)
    assert p.fecha == date(2026, 11, 10)
    assert "publicada" in texto.lower()


@pytest.mark.parametrize(
    "args",
    ["", "abc", "{id}", "{id} https://ejemplo.com/x", "{id} no-es-link", "{id} {link} extra", "99999 {link}"],
)
def test_publicada_invalida_no_cambia_nada(bot, args):
    p = pieza()
    texto = cmd(bot, "/publicada " + args.format(id=p.pk, link=LINK))
    p.refresh_from_db()
    assert (p.estado, p.link) == ("programado", "")
    assert "/publicada" in texto or "No encontré" in texto


def test_metricas_subconjunto_y_puntaje(bot):
    p = pieza(estado="publicado")
    with freeze_time("2026-11-11 12:00:00"):
        texto = cmd(bot, f"/metricas {p.pk} likes 40 guardados 5 comentarios 3 compartidos 2 alcance 900 consultas 1")
    p.refresh_from_db()
    assert (p.likes, p.guardados, p.comentarios, p.compartidos, p.alcance, p.consultas) == (40, 5, 3, 2, 900, 1)
    assert p.metricas_actualizadas == datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc)
    assert f"{p.puntaje():.1f}" in texto


def test_metricas_parcial_deja_el_resto(bot):
    p = pieza(estado="publicado", likes=1, alcance=10)
    cmd(bot, f"/metricas {p.pk} guardados 7")
    p.refresh_from_db()
    assert (p.likes, p.guardados, p.alcance) == (1, 7, 10)


@pytest.mark.parametrize(
    "args",
    [
        "{id}", "{id} likes", "{id} likes x", "{id} likes -3", "{id} fotos 3", "{id} likes 3 guardados",
        "{id} likes 3 likes 4", "likes 3", "{id} likes 2.5", "99999 likes 3",
    ],
)
def test_metricas_invalidas_no_cambian_datos(bot, args):
    p = pieza(estado="publicado", likes=1)
    texto = cmd(bot, "/metricas " + args.format(id=p.pk))
    p.refresh_from_db()
    assert p.likes == 1 and p.guardados is None and p.metricas_actualizadas is None
    assert "/metricas" in texto or "No encontré" in texto


def test_metricas_sin_args_muestra_uso(bot):
    assert "/metricas <id> likes 40" in cmd(bot, "/metricas")


def test_publicadas_lista_las_ultimas_10_sin_metricas(bot):
    sin = [pieza(idea=f"P{i}", estado="publicado", fecha=date(2026, 11, i + 1)) for i in range(12)]
    pieza(idea="Con metricas", estado="publicado", likes=3)
    pieza(idea="Programada", estado="programado")
    texto = cmd(bot, "/publicadas")
    lineas = [ln for ln in texto.splitlines() if ln.startswith("#")]
    assert len(lineas) == 10
    assert "Con metricas" not in texto and "Programada" not in texto
    assert lineas[0].startswith(f"#{sin[-1].pk} ") and "P11" in lineas[0] and "12/11" in lineas[0]


def test_publicadas_vacio(bot):
    assert "no hay" in cmd(bot, "/publicadas").lower()
