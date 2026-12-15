"""Aprobar el día: a la noche se aprueba lo de mañana y queda programado para su hora."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.urls import reverse
from freezegun import freeze_time

from apps.estudio.models import PiezaContenido
from apps.marketing.models import PublicacionProgramada, RenderPieza, SlotPublicacion
from apps.panel.views_aprobar import dia_a_aprobar

pytestmark = pytest.mark.django_db
R = RenderPieza.Estado
MANANA = date(2026, 12, 15)
AHORA = "2026-12-14 22:00:00-03:00"
URL = reverse("panel:marketing_aprobar")
ACCION = reverse("panel:marketing_aprobar_accion")


def _pieza(formato="carrusel", idea="Tres señales", hora=time(19, 0), caption=""):
    pieza = PiezaContenido.objects.create(idea=idea, formato=formato, fecha=MANANA, hora=hora, caption=caption)
    SlotPublicacion.objects.create(semana=date(2026, 12, 14), fecha=MANANA, hora=hora, formato=formato, pieza=pieza)
    archivos = [f"marketing/{pieza.pk}/1/01.png", f"marketing/{pieza.pk}/1/02.png"]
    render = RenderPieza.objects.create(pieza=pieza, version=1, estado=R.LISTO, archivos=archivos,
                                        guion={"caption": "Caption del guion"})
    return pieza, render


def test_dia_a_aprobar():
    tz = ZoneInfo("America/Argentina/Cordoba")
    assert dia_a_aprobar(datetime(2026, 12, 14, 22, tzinfo=tz)) == date(2026, 12, 15)
    assert dia_a_aprobar(datetime(2026, 12, 15, 1, tzinfo=tz)) == date(2026, 12, 15)


@freeze_time(AHORA)
def test_muestra_lo_de_manana_con_placas_y_caption(staff_client):
    _pieza()
    SlotPublicacion.objects.create(semana=date(2026, 12, 14), fecha=MANANA, hora=time(12), formato="historia")
    html = staff_client.get(URL).content.decode()
    assert "Tres señales" in html and "02.png" in html and "Caption del guion" in html
    assert "Sin pieza todavía" in html and "Aprobar" in html


@freeze_time(AHORA)
def test_aprobar_guarda_caption_y_programa_a_la_hora(staff_client):
    pieza, render = _pieza()
    resp = staff_client.post(ACCION, {"accion": "aprobar", "render": render.pk, "caption": "Mi caption final"})
    assert resp.status_code == 302
    render.refresh_from_db()
    pieza.refresh_from_db()
    assert render.estado == R.APROBADO and pieza.caption == "Mi caption final"
    prog = PublicacionProgramada.objects.get(render=render)
    assert prog.estado == "programada"
    assert prog.cuando.astimezone(ZoneInfo("America/Argentina/Cordoba")).hour == 19


@freeze_time(AHORA)
def test_carrusel_sin_caption_no_se_aprueba(staff_client):
    _, render = _pieza()
    staff_client.post(ACCION, {"accion": "aprobar", "render": render.pk, "caption": "  "})
    render.refresh_from_db()
    assert render.estado == R.LISTO


@freeze_time(AHORA)
def test_historia_se_aprueba_sin_caption(staff_client):
    _, render = _pieza(formato="historia")
    staff_client.post(ACCION, {"accion": "aprobar", "render": render.pk})
    render.refresh_from_db()
    assert render.estado == R.APROBADO


@freeze_time(AHORA)
def test_aprobar_todo(staff_client):
    _, r1 = _pieza(idea="Uno", caption="ya tenía")
    _, r2 = _pieza(idea="Dos", formato="historia", hora=time(12))
    resp = staff_client.post(ACCION, {"accion": "aprobar_todo", "fecha": "2026-12-15", f"caption_{r1.pk}": "editado"})
    assert resp.status_code == 302
    r1.refresh_from_db()
    r2.refresh_from_db()
    assert r1.estado == r2.estado == R.APROBADO
    assert r1.pieza.caption == "editado"


@freeze_time(AHORA)
def test_rechazar_pide_otra_version(staff_client, settings, monkeypatch):
    from apps.marketing import tasks

    encoladas = []
    monkeypatch.setattr(tasks.generar_pieza, "delay", lambda pk: encoladas.append(pk))
    pieza, render = _pieza()
    staff_client.post(ACCION, {"accion": "rechazar", "render": render.pk, "motivo": "El título no engancha"})
    render.refresh_from_db()
    assert render.estado == R.RECHAZADO and render.motivo_rechazo == "El título no engancha"
    assert encoladas == [pieza.pk]


def test_solo_staff(user_client):
    assert user_client.get(URL).status_code == 302


@freeze_time(AHORA)
def test_muestra_el_concepto_visual_del_reel(staff_client):
    _, render = _pieza(formato="reel")
    render.guion = {"caption": "c", "concepto": "La noche de un comercio contada desde el chat"}
    render.save()
    html = staff_client.get(URL).content.decode()
    assert "La noche de un comercio contada desde el chat" in html


@freeze_time(AHORA)
def test_muestra_la_critica_del_guion(staff_client):
    _, render = _pieza()
    render.critica = {"veredicto": "mejorar", "general": 3.4, "rondas": 2, "problemas": ["escena 1: gancho genérico"]}
    render.save()
    html = staff_client.get(URL).content.decode()
    assert "Crítico · 3,4/5" in html or "Crítico · 3.4/5" in html
    assert "escena 1: gancho genérico" in html and "2 reescrituras" in html


def _slot_hablado():
    from apps.marketing.models import GuionReel

    g = GuionReel.objects.create(semana=date(2026, 12, 14), titulo="Ulisao atiende cuando vos no podés",
                                 gancho="¿Cuántas consultas perdés de noche?", guion="## Toma 1\nHablás a cámara…")
    return SlotPublicacion.objects.create(semana=date(2026, 12, 14), fecha=MANANA, hora=time(19, 0),
                                          formato="reel", guion=g, pilar="educacion")


@freeze_time(AHORA)
def test_reel_hablado_muestra_boton_generar(staff_client):
    _slot_hablado()
    html = staff_client.get(URL).content.decode()
    assert "Reel hablado: lo grabás vos" in html and 'value="generar"' in html


@freeze_time(AHORA)
def test_generar_arma_reel_animado_con_el_contenido_del_guion(staff_client, monkeypatch):
    from apps.marketing import tasks

    encoladas = []
    monkeypatch.setattr(tasks.generar_pieza, "delay", lambda pk: encoladas.append(pk))
    slot = _slot_hablado()
    r = staff_client.post(ACCION, {"accion": "generar", "slot": slot.pk})
    assert r.status_code == 302
    slot.refresh_from_db()
    p = slot.pieza
    assert p is not None and p.formato == "reel" and p.idea == "Ulisao atiende cuando vos no podés"
    assert "Hablás a cámara" in p.texto and "¿Cuántas consultas" in p.texto
    assert (p.fecha, p.hora) == (MANANA, time(19, 0))
    assert encoladas == [p.pk]
    # Ya no pide grabarlo: queda como pieza (generándose) y el botón no se repite.
    html = staff_client.get(URL).content.decode()
    assert 'value="generar"' not in html
    staff_client.post(ACCION, {"accion": "generar", "slot": slot.pk})
    assert PiezaContenido.objects.filter(formato="reel").count() == 1


def test_generar_solo_para_reels_hablados(staff_client):
    pieza, _ = _pieza()
    slot = SlotPublicacion.objects.get(pieza=pieza)
    slot.pieza = None
    slot.save()
    staff_client.post(ACCION, {"accion": "generar", "slot": slot.pk})
    assert not PiezaContenido.objects.filter(formato="reel").exists()
