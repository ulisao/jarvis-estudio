from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from freezegun import freeze_time
from django.urls import reverse

from apps.estudio.models import Compromiso, Tarea
from core.contracts import Item

pytestmark = pytest.mark.django_db
CBA = ZoneInfo("America/Argentina/Cordoba")
LUNES = "2026-10-26"
HX = {"HTTP_HX_REQUEST": "true"}


@pytest.fixture(autouse=True)
def sin_calendario(monkeypatch):
    monkeypatch.setattr("apps.panel.views_agenda.eventos_dia", lambda dia: [])


def comp(titulo, y, m, d, h=10, **kw):
    return Compromiso.objects.create(titulo=titulo, inicio=datetime(y, m, d, h, 0, tzinfo=CBA), **kw)


@freeze_time("2026-10-28 12:00:00")  # sin congelar, "Otra semana" aparece en Atrasadas cuando pasa la fecha
def test_semana_muestra_tareas_y_compromisos_de_la_semana(staff_client):
    Tarea.objects.create(titulo="Entregar web", fecha=date(2026, 10, 27))
    Tarea.objects.create(titulo="Otra semana", fecha=date(2026, 11, 10))
    comp("Reunión con Ana", 2026, 11, 1)  # domingo de la semana
    comp("Fuera de semana", 2026, 11, 2)
    html = staff_client.get(reverse("panel:agenda"), {"semana": "2026-10-28"}).content.decode()
    assert "Entregar web" in html and "Reunión con Ana" in html
    assert "Otra semana" not in html and "Fuera de semana" not in html


def test_navegacion_semana_anterior_y_siguiente(staff_client):
    r = staff_client.get(reverse("panel:agenda"), {"semana": "2026-10-28"})
    assert r.context["lunes"] == date(2026, 10, 26)
    assert r.context["anterior"] == date(2026, 10, 19) and r.context["siguiente"] == date(2026, 11, 2)
    assert len(r.context["dias"]) == 7


def test_semana_invalida_cae_en_la_actual(staff_client):
    r = staff_client.get(reverse("panel:agenda"), {"semana": "basura"})
    assert r.status_code == 200 and r.context["lunes"].weekday() == 0


def test_sin_fecha_y_atrasadas(staff_client):
    Tarea.objects.create(titulo="Algún día")
    Tarea.objects.create(titulo="Vieja", fecha=date(2020, 1, 1))
    Tarea.objects.create(titulo="Vieja hecha", fecha=date(2020, 1, 1), estado="hecha")
    r = staff_client.get(reverse("panel:agenda"), {"semana": LUNES})
    assert [t.titulo for t in r.context["sin_fecha"]] == ["Algún día"]
    assert [t.titulo for t in r.context["atrasadas"]] == ["Vieja"]


def test_eventos_de_google_calendar_se_muestran(staff_client, monkeypatch):
    ev = Item("Cita médica", "Calendario", datetime(2026, 10, 29, 9, 30, tzinfo=CBA), url="https://g.co/x", id="gcal:1")
    monkeypatch.setattr("apps.panel.views_agenda.eventos_dia", lambda dia: [ev] if dia == date(2026, 10, 29) else [])
    html = staff_client.get(reverse("panel:agenda"), {"semana": LUNES}).content.decode()
    assert "Cita médica" in html and "Google Calendar" in html


def test_calendario_caido_o_sin_configurar_degrada_en_silencio(staff_client, monkeypatch):
    def boom(dia):
        raise RuntimeError("sin credencial")

    monkeypatch.setattr("apps.panel.views_agenda.eventos_dia", boom)
    Tarea.objects.create(titulo="Sigue andando", fecha=date(2026, 10, 27))
    r = staff_client.get(reverse("panel:agenda"), {"semana": LUNES})
    assert r.status_code == 200 and "Sigue andando" in r.content.decode()


def test_crear_tarea_htmx_devuelve_la_semana(staff_client):
    r = staff_client.post(reverse("panel:tarea_crear"),
                          {"titulo": "Facturar", "fecha": "2026-10-27", "hora": "09:30", "semana": LUNES}, **HX)
    t = Tarea.objects.get()
    assert (t.titulo, t.fecha, t.hora) == ("Facturar", date(2026, 10, 27), time(9, 30))
    assert r.status_code == 200 and "Facturar" in r.content.decode() and "<html" not in r.content.decode()


def test_crear_tarea_sin_htmx_redirige(staff_client):
    r = staff_client.post(reverse("panel:tarea_crear"), {"titulo": "Facturar", "semana": LUNES})
    assert r.status_code == 302 and Tarea.objects.count() == 1


def test_crear_tarea_sin_titulo_no_guarda_y_avisa(staff_client):
    r = staff_client.post(reverse("panel:tarea_crear"), {"titulo": "  ", "semana": LUNES}, **HX)
    assert not Tarea.objects.exists() and "obligatorio" in r.content.decode().lower()


def test_cambiar_estado_de_tarea(staff_client):
    t = Tarea.objects.create(titulo="X", fecha=date(2026, 10, 27))
    staff_client.post(reverse("panel:tarea_estado", args=[t.pk]), {"estado": "hecha", "semana": LUNES}, **HX)
    t.refresh_from_db()
    assert t.estado == "hecha"
    r = staff_client.post(reverse("panel:tarea_estado", args=[t.pk]), {"estado": "mala"}, **HX)
    assert r.status_code == 400


def test_editar_tarea(staff_client):
    t = Tarea.objects.create(titulo="X", fecha=date(2026, 10, 27))
    url = reverse("panel:tarea_editar", args=[t.pk])
    assert staff_client.get(url).status_code == 200
    r = staff_client.post(url, {"titulo": "Y", "fecha": "2026-10-28", "estado": "en_curso", "lugar": "", "notas": "n"})
    t.refresh_from_db()
    assert r.status_code == 302 and (t.titulo, t.fecha, t.estado) == ("Y", date(2026, 10, 28), "en_curso")
    assert "obligatorio" in staff_client.post(url, {"titulo": "", "estado": "pendiente"}).content.decode().lower()


def test_borrar_tarea_con_htmx_redirige_a_la_agenda(staff_client):
    t = Tarea.objects.create(titulo="X")
    r = staff_client.post(reverse("panel:tarea_borrar", args=[t.pk]), {"semana": LUNES}, **HX)
    assert not Tarea.objects.exists()
    assert r["HX-Redirect"].startswith(reverse("panel:agenda"))


def test_compromiso_crud(staff_client):
    r = staff_client.post(reverse("panel:compromiso_crear"),
                          {"titulo": "Dentista", "inicio": "2026-10-28T15:30", "semana": LUNES}, **HX)
    c = Compromiso.objects.get()
    assert c.inicio.astimezone(CBA).hour == 15 and "Dentista" in r.content.decode()
    url = reverse("panel:compromiso_editar", args=[c.pk])
    assert staff_client.get(url).status_code == 200
    staff_client.post(url, {"titulo": "Dentista 2", "inicio": "2026-10-28T16:00", "todo_el_dia": "on"})
    c.refresh_from_db()
    assert c.titulo == "Dentista 2" and c.todo_el_dia
    staff_client.post(reverse("panel:compromiso_borrar", args=[c.pk]))
    assert not Compromiso.objects.exists()


def test_mutaciones_piden_staff_y_post(staff_client):
    from django.test import Client

    t = Tarea.objects.create(titulo="X")
    assert Client().post(reverse("panel:tarea_borrar", args=[t.pk])).status_code == 302
    assert Tarea.objects.count() == 1
    assert staff_client.get(reverse("panel:tarea_borrar", args=[t.pk])).status_code == 405
