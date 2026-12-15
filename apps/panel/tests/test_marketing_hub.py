"""Área de marketing del panel (2026-12): semana, guiones y videos, radar y métricas; demos de leads
desde el panel; bandeja del inicio y costos por equipo."""

from datetime import timedelta
from unittest import mock

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.estudio.models import PiezaContenido
from apps.leads.models import Lead
from apps.marketing.models import (
    BriefSemanal,
    CuentaReferencia,
    EntregaSemanal,
    GuionReel,
    PostReferencia,
    PublicacionIG,
    VideoEditado,
)

pytestmark = pytest.mark.django_db


def _lunes():
    hoy = timezone.localdate()
    return hoy - timedelta(days=hoy.weekday())


@pytest.mark.parametrize("name", ["marketing", "marketing_produccion", "marketing_radar", "marketing_metricas"])
def test_pestanas_responden_vacias_y_tienen_la_barra(staff_client, name):
    html = staff_client.get(reverse(f"panel:{name}")).content.decode()
    assert 'class="tabs"' in html
    for label in ("Semana", "Calendario", "Guiones y videos", "Radar y tendencias", "Métricas"):
        assert label in html


def test_pestanas_requieren_staff(client):
    assert client.get(reverse("panel:marketing")).status_code == 302


def test_contenido_comparte_la_barra(staff_client):
    assert 'class="tabs"' in staff_client.get(reverse("panel:contenido")).content.decode()


def test_sidebar_agrupa_por_area(staff_client):
    html = staff_client.get(reverse("panel:inicio")).content.decode()
    for grupo in ("Ventas", "Marketing", "Día a día", "Plata"):
        assert f'<div class="nav__title">{grupo}</div>' in html


def test_semana_sin_plan_usa_las_piezas_con_fecha(staff_client):
    lunes = _lunes()
    PiezaContenido.objects.create(idea="Carrusel de señales", fecha=lunes + timedelta(days=2), formato="carrusel")
    GuionReel.objects.create(semana=lunes, numero=1, titulo="Por qué tu web tarda", guion="# Gancho")
    EntregaSemanal.objects.create(semana=lunes, link="https://drive.google.com/x")
    html = staff_client.get(reverse("panel:marketing")).content.decode()
    assert "Carrusel de señales" in html and "Por qué tu web tarda" in html
    assert "https://drive.google.com/x" in html
    assert "slot--carrusel" in html


def test_semana_usa_el_plan_del_equipo_de_marketing_si_existe(staff_client):
    lunes = _lunes()
    plan = {
        "semana": lunes,
        "slots": [{"fecha": (lunes + timedelta(days=1)).isoformat(), "hora": "20:30", "formato": "reel", "pilar": "educacion",
                   "motivo": "Martes a la noche rinde más", "estado": "sugerido", "titulo": "Reel del bot"}],
        "cantidades": {"feed": 2, "reels": 1, "carruseles": 1, "historias": 4, "motivo": "Cuenta chica: constancia"},
        "dias_sin_publicar": [{"fecha": (lunes + timedelta(days=6)).isoformat(), "motivo": "Domingo flojo"}],
        "mejores_horarios": [{"dia": "Martes", "hora": "20:00", "puntaje": 1.2, "fuente": "propio"}],
        "resumen": "**Esta semana** va un reel.",
    }
    with mock.patch("apps.panel.views_marketing_hub._plan_semana", return_value=plan):
        html = staff_client.get(reverse("panel:marketing")).content.decode()
    assert "Reel del bot" in html and "Martes a la noche rinde más" in html
    assert "Domingo flojo" in html and "20:00" in html and "20:30" in html
    assert "Cuenta chica: constancia" in html
    assert "<strong>Esta semana</strong>" in html


def test_marcar_guion_grabado(staff_client):
    g = GuionReel.objects.create(semana=_lunes(), numero=1, titulo="X", guion="y")
    r = staff_client.post(reverse("panel:guion_grabado", args=[g.pk]))
    assert r.status_code == 302
    g.refresh_from_db()
    assert g.grabado


def test_produccion_lista_guiones_y_videos(staff_client):
    GuionReel.objects.create(semana=_lunes(), numero=1, titulo="Guion uno", guion="**hola**", caption="cap")
    VideoEditado.objects.create(nombre="crudo.mp4", estado="listo", drive_link="https://drive.google.com/v")
    html = staff_client.get(reverse("panel:marketing_produccion")).content.decode()
    assert "Guion uno" in html and "<strong>hola</strong>" in html and "crudo.mp4" in html


def test_radar_muestra_brief_y_outliers(staff_client):
    BriefSemanal.objects.create(semana=_lunes(), markdown="## Qué copiar\n- carruseles con preguntas")
    c = CuentaReferencia.objects.create(usuario="competidor")
    PostReferencia.objects.create(cuenta=c, shortcode="abc", caption="Post que explotó", es_outlier=True, factor=4.2,
                                  fecha=timezone.now())
    html = staff_client.get(reverse("panel:marketing_radar")).content.decode()
    assert "Qué copiar" in html and "Post que explotó" in html and ("4,2" in html or "4.2" in html) and "@competidor" in html


def test_metricas_agrupa_por_formato_dia_y_franja(staff_client):
    ahora = timezone.now()
    PublicacionIG.objects.create(ig_id="1", producto="REELS", tipo="VIDEO", fecha=ahora - timedelta(days=2),
                                 alcance=1000, guardados=10, compartidos=5, caption="Reel A")
    PublicacionIG.objects.create(ig_id="2", tipo="CAROUSEL_ALBUM", fecha=ahora - timedelta(days=40),
                                 alcance=400, guardados=8, compartidos=1, caption="Carrusel B")
    r = staff_client.get(reverse("panel:marketing_metricas"))
    html = r.content.decode()
    assert "Reel A" in html and "Carrusel B" in html
    assert r.context["kpis"]["alcance"]["valor"] == 1000
    assert {f["label"] for f in r.context["por_formato"]} == {"Reel", "Carrusel"}
    reel = next(f for f in r.context["por_formato"] if f["label"] == "Reel")
    assert reel["tasa"] == 2.0  # (5*2 + 10) * 100 / 1000


def test_bandeja_del_inicio_junta_pendientes_de_las_areas(staff_client):
    Lead.objects.create(nombre="T", status="sugerido", dossier={"resumen": "x", "necesidad": "landing"})
    GuionReel.objects.create(semana=_lunes(), numero=1, titulo="G", guion="g")
    r = staff_client.get(reverse("panel:inicio"))
    textos = [i["texto"].lower() for i in r.context["bandeja"]]
    assert any("demo" in t for t in textos)
    assert any("grabar reel" in t for t in textos)


def test_costos_muestra_topes_por_equipo(staff_client):
    html = staff_client.get(reverse("panel:costos")).content.decode()
    assert "Dossiers de leads" in html and "Guiones, piezas y brief" in html


def test_cola_de_instagram_en_semana_y_botones(staff_client, settings):
    from apps.marketing.models import PublicacionProgramada as Prog
    from apps.marketing.models import RenderPieza

    settings.IG_PUBLICAR_ACTIVO = False
    pieza = PiezaContenido.objects.create(idea="Carrusel aprobado", formato="carrusel")
    r = RenderPieza.objects.create(pieza=pieza, version=1, estado="aprobado", archivos=["marketing/1/1/a.png"])
    prog = Prog.objects.create(render=r, pieza=pieza)
    html = staff_client.get(reverse("panel:marketing")).content.decode()
    assert "Para subir a Instagram" in html and "Carrusel aprobado" in html and "Publicar ahora" in html
    resp = staff_client.post(reverse("panel:ig_publicacion", args=[prog.pk]), {"accion": "ahora"}, follow=True)
    assert "subida automática está apagada" in resp.content.decode()
    prog.refresh_from_db()
    assert prog.cuando is not None and prog.estado == "programada"
    staff_client.post(reverse("panel:ig_publicacion", args=[prog.pk]), {"accion": "cancelar"})
    prog.refresh_from_db()
    assert prog.estado == "cancelada"
    assert staff_client.post(reverse("panel:ig_publicacion", args=[prog.pk]), {"accion": "x"}).status_code == 400


def test_vista_demos_agrupa_por_armar_hechas_y_no_van(staff_client):
    Lead.objects.create(nombre="Por armar", dossier={"resumen": "a", "necesidad": "landing"})
    Lead.objects.create(nombre="Ya hecha", dossier={"resumen": "b", "necesidad": "landing"}, demo={"estado": "hecha"})
    Lead.objects.create(nombre="Sin necesidad", dossier={"resumen": "c", "necesidad": "ninguno"})
    r = staff_client.get(reverse("panel:leads"), {"vista": "demos"})
    grupos = {g["estado"]: [l.nombre for l in g["leads"]] for g in r.context["grupos_demo"]}
    assert grupos == {"por_armar": ["Por armar"], "hecha": ["Ya hecha"], "no_va": ["Sin necesidad"]}
    assert "Brief .md" in r.content.decode() and "Construir igual" not in r.content.decode()


def test_radar_muestra_analisis_y_patrones(staff_client):
    from apps.marketing.models import AnalisisPost

    for i, u in enumerate(["uno", "dos"]):
        c = CuentaReferencia.objects.create(usuario=u)
        p = PostReferencia.objects.create(cuenta=c, shortcode=f"s{i}", es_outlier=True, factor=5.0, confianza="alta",
                                          motivo=f"5× la mediana de vistas de @{u}", fecha=timezone.now())
        AnalisisPost.objects.create(post=p, gancho="Cuánto pierde un comercio por contestar tarde", tipo_gancho="perdida",
                                    estructura="problema_solucion", intencion="consultas", cta="guardar",
                                    formato_visual="motion_texto", recursos=["numero_grande"],
                                    por_que="Pone un costo concreto.", adaptacion="Mostrar las consultas de noche.")
    html = staff_client.get(reverse("panel:marketing_radar")).content.decode()
    assert "Patrones que se repiten" in html and "Plata o tiempo que se pierde" in html
    assert "2 cuentas" in html and "Número grande" in html
    assert "Mostrar las consultas de noche." in html and "5× la mediana de vistas de @uno" in html
