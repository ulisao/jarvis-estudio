"""Equipo de marketing: calendario (días y horas), plan semanal y radar de virales (sin red)."""

import json
from datetime import date, datetime, time, timedelta
from io import StringIO

import httpx
import pytest
import respx
from django.core.management import call_command
from django.utils import timezone
from freezegun import freeze_time

from apps.estudio.models import PiezaContenido
from apps.marketing import calendario, plan, tendencias
from apps.marketing.models import (
    CuentaReferencia,
    GuionReel,
    PostReferencia,
    PublicacionIG,
    RenderPieza,
    SlotPublicacion,
    Tendencia,
)
from apps.marketing.pipeline import aprobar
from apps.marketing.tasks import plan_semanal
from core.costs.models import ApiCost

from .conftest import crear_pieza

pytestmark = pytest.mark.django_db

LUNES = date(2026, 12, 7)


def local(d: date, h: int):
    return timezone.make_aware(datetime.combine(d, time(h, 0)))


# --- calendario -------------------------------------------------------------------------------------


def test_sin_datos_usa_el_punto_de_partida():
    tabla = calendario.puntajes()
    assert len(tabla) == 7 * len(calendario.FRANJAS)
    assert {v["fuente"] for v in tabla.values()} == {"default"}
    assert calendario.puntaje_dia(1, tabla) > calendario.puntaje_dia(6, tabla)  # martes > domingo
    assert calendario.mejores_horarios(1, tabla)[0]["hora"] == "19:00"


def test_la_competencia_y_tus_metricas_mueven_los_horarios():
    cuenta = CuentaReferencia.objects.create(usuario="otra")
    domingo = LUNES - timedelta(days=1)
    for i in range(6):  # a la competencia los domingos a las 10 le va muy bien
        PostReferencia.objects.create(cuenta=cuenta, shortcode=f"c{i}", fecha=local(domingo - timedelta(weeks=i), 10), factor=4.0)
    with freeze_time(local(LUNES, 7)):
        tabla = calendario.puntajes()
    assert tabla[(6, 10)]["fuente"] == "competencia"
    assert tabla[(6, 10)]["puntaje"] > tabla[(1, 19)]["puntaje"]

    # Tus publicaciones pesan doble: los jueves a las 12 te va mal.
    for i in range(4):
        PublicacionIG.objects.create(ig_id=f"m{i}", fecha=local(LUNES + timedelta(days=3) - timedelta(weeks=i + 1), 12), alcance=100, likes=1)
    for i in range(4):
        PublicacionIG.objects.create(ig_id=f"b{i}", fecha=local(LUNES + timedelta(days=1) - timedelta(weeks=i + 1), 19), alcance=100, likes=20, guardados=5)
    with freeze_time(local(LUNES, 7)):
        tabla = calendario.puntajes()
    assert tabla[(3, 12)]["fuente"] == "propio" and tabla[(3, 12)]["puntaje"] < calendario.PRIORES[(3, 12)]
    assert tabla[(1, 19)]["puntaje"] > calendario.PRIORES[(1, 19)]


# --- plan ---------------------------------------------------------------------------------------------


@pytest.fixture
def banco(activo, settings):
    settings.PLAN_FEED_POR_SEMANA = 4
    settings.PLAN_REELS_POR_SEMANA = 2
    settings.PLAN_REELS_ANIMADOS_POR_SEMANA = 0  # estos tests miran los reels hablados
    settings.PLAN_HISTORIAS_POR_SEMANA = 2
    g1 = GuionReel.objects.create(semana=LUNES, numero=1, titulo="Reel uno", gancho="Gancho 1", guion="…")
    g2 = GuionReel.objects.create(semana=LUNES, numero=2, titulo="Reel dos", gancho="Gancho 2", guion="…")
    c1 = crear_pieza("Carrusel viejo", semana="banco")
    c2 = crear_pieza("Carrusel con render", semana="banco")
    RenderPieza.objects.create(pieza=c2, version=1, estado=RenderPieza.Estado.LISTO)
    h1 = crear_pieza("Historia uno", formato="historia", semana="banco")
    return {"guiones": [g1, g2], "carruseles": [c1, c2], "historia": h1}


def test_plan_reparte_dias_horas_y_formatos(banco, notifier):
    with freeze_time(local(LUNES, 7)):
        slots = plan.generar_plan()
    feed = [s for s in slots if s.formato != "historia"]
    historias = [s for s in slots if s.formato == "historia"]
    assert len(feed) == 4 and len(historias) == 2
    dias_feed = sorted(s.fecha.weekday() for s in feed)
    assert sum(1 for a, b in zip(dias_feed, dias_feed[1:]) if b - a == 1) <= 2  # pocos días seguidos
    assert 6 not in dias_feed  # el domingo (el que menos rinde) no lleva feed
    reels = [s for s in feed if s.formato == "reel"]
    assert [s.guion.titulo for s in reels] == ["Reel uno", "Reel dos"]
    mejor_reel = min(calendario.puntaje_dia(s.fecha.weekday()) for s in reels)
    assert all(calendario.puntaje_dia(s.fecha.weekday()) <= mejor_reel for s in feed if s.formato == "carrusel")
    carruseles = [s for s in feed if s.formato == "carrusel"]
    assert carruseles[0].pieza is not None
    assert {s.pieza.idea for s in carruseles if s.pieza} == {"Carrusel con render", "Carrusel viejo"}
    con_render = PiezaContenido.objects.get(idea="Carrusel con render")
    slot = SlotPublicacion.objects.get(pieza=con_render)
    assert (con_render.fecha, con_render.hora) == (slot.fecha, slot.hora)
    assert {s.fecha for s in historias}.isdisjoint({s.fecha for s in feed})
    assert all(s.motivo for s in slots)
    texto = notifier.last.text
    assert "Plan de la semana del 07/12" in texto and "Reel uno" in texto and "Sin publicar" in texto


def test_rehacer_respeta_lo_publicado_y_el_finde_planifica_la_que_viene(banco, notifier):
    with freeze_time(local(LUNES, 7)):
        plan.generar_plan()
        primero = SlotPublicacion.objects.filter(formato="reel").first()
        primero.estado = SlotPublicacion.Estado.PUBLICADO
        primero.save()
        plan.generar_plan()
    assert SlotPublicacion.objects.filter(pk=primero.pk).exists()
    assert SlotPublicacion.objects.filter(semana=LUNES).exclude(formato="historia").count() == 4
    assert plan.semana_a_planificar(LUNES + timedelta(days=6)) == LUNES + timedelta(days=7)


def test_a_media_semana_solo_usa_los_dias_que_quedan(banco, notifier):
    jueves = LUNES + timedelta(days=3)
    with freeze_time(local(jueves, 20)):
        slots = plan.generar_plan()
    assert all(s.fecha >= jueves for s in slots)
    assert all(s.hora.hour > 21 or s.fecha > jueves for s in slots)


def test_reels_de_mas_si_rinden_mas(activo, settings):
    settings.PLAN_FEED_POR_SEMANA, settings.PLAN_REELS_POR_SEMANA = 4, 2
    hace = timezone.now() - timedelta(days=5)
    for i in range(3):
        PublicacionIG.objects.create(ig_id=f"r{i}", producto="REELS", fecha=hace, alcance=100, compartidos=10)
        PublicacionIG.objects.create(ig_id=f"f{i}", producto="FEED", fecha=hace, alcance=100, compartidos=2)
    c = plan.cantidades()
    assert (c["reels"], c["carruseles"]) == (3, 1) and "uno más" in c["motivo"]


def test_aprobar_un_render_con_lugar_lo_programa(banco, notifier):
    with freeze_time(local(LUNES, 7)):
        plan.generar_plan(avisar=False)
    pieza = PiezaContenido.objects.get(idea="Carrusel con render")
    aprobar(pieza.renders.get())
    pieza.refresh_from_db()
    assert pieza.estado == PiezaContenido.Estado.PROGRAMADO
    assert SlotPublicacion.objects.get(pieza=pieza).estado == SlotPublicacion.Estado.LISTO


def test_recordatorio_del_dia_y_marcar_publicados(banco, notifier):
    with freeze_time(local(LUNES, 7)):
        slots = plan.generar_plan(avisar=False)
    reel = next(s for s in slots if s.formato == "reel")
    with freeze_time(local(reel.fecha, 9)):
        assert plan.recordatorio_del_dia() >= 1
        assert "Hoy toca publicar" in notifier.last.text and "Gancho" in notifier.last.text
        assert plan.recordatorio_del_dia() == 0  # una sola vez
    PublicacionIG.objects.create(ig_id="x", producto="REELS", fecha=local(reel.fecha, 19))
    with freeze_time(local(reel.fecha + timedelta(days=1), 6)):
        plan.marcar_publicados()
    reel.refresh_from_db()
    assert reel.estado == SlotPublicacion.Estado.PUBLICADO


def test_plan_semana_para_el_panel_y_comando(banco, notifier):
    with freeze_time(local(LUNES, 7)):
        plan_semanal.apply().get()
        d = plan.plan_semana()
        out = StringIO()
        call_command("plan_semana", "--ver", "--horarios", stdout=out)
    assert d["semana"] == "2026-12-07" and len(d["slots"]) == 6
    assert {"dia", "hora", "formato", "motivo", "titulo", "estado", "guion_titulo"} <= set(d["slots"][0])
    assert len(d["dias_sin_publicar"]) == 7 - len({s["fecha"] for s in d["slots"]})
    assert d["mejores_horarios"] and "resumen" in d
    assert "Plan de la semana" in out.getvalue() and "domingo" in out.getvalue()


# --- virales ----------------------------------------------------------------------------------------


def reel(sc, likes, dias=1, audio=None, original=False, vistas=1000, tag="emprendedoresargentinos"):
    return {
        "shortCode": sc, "productType": "clips", "type": "Video", "likesCount": likes, "commentsCount": 10,
        "videoPlayCount": vistas, "ownerUsername": f"cuenta_{sc}", "caption": f"caption {sc} <script>",
        "timestamp": (timezone.now() - timedelta(days=dias)).isoformat(), "hashtags": [tag],
        "url": f"https://www.instagram.com/reel/{sc}/",
        "musicInfo": {"audio_id": audio or f"orig-{sc}", "song_name": f"Tema {audio}", "artist_name": "Artista", "uses_original_audio": original},
    }


def post(sc, likes, dias=1):
    return {"shortCode": sc, "productType": "feed", "type": "Sidecar", "likesCount": likes, "commentsCount": 3,
            "ownerUsername": "pyme", "timestamp": (timezone.now() - timedelta(days=dias)).isoformat(),
            "inputUrl": "https://www.instagram.com/explore/tags/pymesargentinas"}


@pytest.fixture
def apify(settings):
    settings.APIFY_TOKEN = "apify-test"
    settings.APIFY_TOPE_MENSUAL_USD = 5
    settings.TENDENCIAS_HASHTAGS = "#EmprendedoresArgentinos, pymesargentinas"
    settings.TENDENCIAS_REELS_POR_HASHTAG = 3
    settings.TENDENCIAS_POSTS_POR_HASHTAG = 2
    return settings


@respx.mock
def test_virales_y_sonidos(apify):
    reels = [reel("a", 500, audio="s1"), reel("b", 900, audio="s1"), reel("c", 50, audio="s2"),
             reel("d", 5000, dias=60), reel("e", 300, original=True)]
    posts = [post("p1", 200), post("p2", 2000, dias=10), {"error": "no_items"}]
    ruta = respx.post(tendencias.RUN_SYNC_URL).mock(side_effect=[httpx.Response(200, json=reels), httpx.Response(200, json=posts)])
    n = tendencias.leer(semana=LUNES)
    pedidos = [json.loads(c.request.content) for c in ruta.calls]
    assert pedidos[0] == {"hashtags": ["emprendedoresargentinos", "pymesargentinas"], "resultsType": "reels", "resultsLimit": 3}
    assert pedidos[1]["resultsType"] == "posts"
    assert ruta.calls[0].request.headers["Authorization"] == "Bearer apify-test"
    assert n == {"reels": 4, "posts": 2, "sonidos": 2}  # el de hace 60 días queda afuera
    top = Tendencia.objects.filter(tipo="reel").order_by("-puntaje").first()
    assert top.shortcode == "b" and top.fuente == "#emprendedoresargentinos" and "<" not in top.caption
    assert Tendencia.objects.filter(tipo="post").order_by("-puntaje").first().shortcode == "p1"  # por día, no total
    sonido = Tendencia.objects.filter(tipo="sonido").order_by("-usos").first()
    assert (sonido.audio_id, sonido.usos) == ("s1", 2)
    assert not Tendencia.objects.filter(tipo="sonido", audio_id="orig-e").exists()
    gasto = ApiCost.objects.filter(concepto=tendencias.CONCEPTO)
    assert gasto.count() == 2 and float(sum(g.usd for g in gasto)) == pytest.approx(0.0026 * 7)
    with freeze_time(LUNES):  # `vigentes` mira los últimos 10 días: fecha fija, no la de hoy
        v = tendencias.vigentes()
    assert v["sonidos"][0]["reels_virales_que_lo_usan"] == 2 and v["reels"][0]["cuenta"] == "@cuenta_b"


@respx.mock
def test_virales_sin_token_o_sin_presupuesto(apify, settings):
    from core.contracts import BudgetExceeded

    settings.APIFY_TOKEN = ""
    with pytest.raises(tendencias.TendenciasError, match="APIFY_TOKEN"):
        tendencias.leer()
    settings.APIFY_TOKEN = "x"
    settings.APIFY_TOPE_MENSUAL_USD = 0
    with pytest.raises(BudgetExceeded):
        tendencias.leer()


def test_virales_llegan_al_brief_y_a_los_guiones(activo):
    Tendencia.objects.create(semana=timezone.localdate(), tipo="sonido", audio_id="s1", cancion="Tema", artista="X", usos=3)
    from apps.marketing import guiones, radar

    assert radar.datos_brief()["virales_del_nicho"]["sonidos"][0]["cancion"] == "Tema"
    assert guiones._datos(1)["virales_del_nicho"]["sonidos"][0]["reels_virales_que_lo_usan"] == 3


def test_plan_con_reels_animados_y_hablados(banco, notifier, settings):
    settings.PLAN_REELS_ANIMADOS_POR_SEMANA = 1
    animado = PiezaContenido.objects.create(idea="Reel animado del banco", formato="reel", estado="idea",
                                            semana=PiezaContenido.Semana.BANCO, pilar="educacion")
    with freeze_time(local(LUNES, 7)):
        slots = plan.generar_plan()
    reels = [s for s in slots if s.formato == "reel"]
    assert len(reels) == 2
    assert reels[0].pieza == animado and reels[0].guion is None and "animado" in reels[0].motivo
    assert reels[1].guion is not None and reels[1].pieza is None and "hablado" in reels[1].motivo
    assert "1 animados" in notifier.last.text
