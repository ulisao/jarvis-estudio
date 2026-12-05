from datetime import date

import pytest
from django.urls import reverse

from apps.estudio.models import PiezaContenido

pytestmark = pytest.mark.django_db
HX = {"HTTP_HX_REQUEST": "true"}


def pieza(idea, **kw):
    return PiezaContenido.objects.create(idea=idea, **kw)


def test_calendario_mensual_por_fecha(staff_client):
    pieza("Carrusel presentación", fecha=date(2026, 10, 6), formato="carrusel")
    pieza("Reel demo", fecha=date(2026, 11, 3))
    pieza("Sin fecha")
    r = staff_client.get(reverse("panel:contenido"), {"vista": "calendario", "mes": "2026-10"})
    dias = {d["fecha"]: d for sem in r.context["semanas"] for d in sem}
    assert [p.idea for p in dias[date(2026, 10, 6)]["piezas"]] == ["Carrusel presentación"]
    assert dias[date(2026, 10, 6)]["en_mes"] and not dias[date(2026, 9, 30)]["en_mes"]
    assert [p.idea for p in r.context["sin_fecha"]] == ["Sin fecha"]
    assert r.context["anterior"] == "2026-09" and r.context["siguiente"] == "2026-11"
    assert "Reel demo" not in r.content.decode()


def test_tablero_por_estado(staff_client):
    pieza("A", estado="idea")
    pieza("B", estado="publicado")
    r = staff_client.get(reverse("panel:contenido"), {"vista": "tablero"})
    cols = {c["estado"]: c for c in r.context["columnas"]}
    assert [p.idea for p in cols["idea"]["piezas"]] == ["A"] and [p.idea for p in cols["publicado"]["piezas"]] == ["B"]


def test_banco_agrupado_por_pilar(staff_client):
    pieza("Tip", semana="banco", pilar="educacion")
    pieza("Demo", semana="banco", pilar="demostracion")
    pieza("Suelta", semana="banco")
    pieza("Lanzamiento", semana="s1", pilar="educacion")
    r = staff_client.get(reverse("panel:contenido"), {"vista": "banco"})
    cols = {c["pilar"]: [p.idea for p in c["piezas"]] for c in r.context["columnas"]}
    assert cols["educacion"] == ["Tip"] and cols["demostracion"] == ["Demo"] and cols[""] == ["Suelta"]


def test_vista_invalida_cae_en_calendario(staff_client):
    assert staff_client.get(reverse("panel:contenido"), {"vista": "zz"}).context["vista"] == "calendario"


def test_crear_pieza_redirige_a_la_ficha(staff_client):
    r = staff_client.post(reverse("panel:pieza_crear"), {"idea": "Nueva", "pilar": "educacion", "formato": "reel"})
    p = PiezaContenido.objects.get()
    assert r.status_code == 302 and r["Location"] == reverse("panel:pieza_detalle", args=[p.pk])
    assert (p.pilar, p.formato) == ("educacion", "reel")
    r = staff_client.post(reverse("panel:pieza_crear"), {"idea": ""})
    assert r.status_code == 302 and PiezaContenido.objects.count() == 1


def test_ficha_completa(staff_client):
    p = pieza("Reel demo")
    url = reverse("panel:pieza_detalle", args=[p.pk])
    assert staff_client.get(url).status_code == 200
    r = staff_client.post(url, {
        "idea": "Reel demo 2", "estado": "programado", "pilar": "demostracion", "formato": "reel", "semana": "s2",
        "objetivo": "utilidad", "rubro": "gastronomía", "fecha": "2026-10-20", "texto": "Texto", "cta": "Escribinos",
        "es_demo": "on", "link": "https://instagram.com/p/x", "resultado": "500 vistas"})
    p.refresh_from_db()
    assert r.status_code == 302
    assert (p.idea, p.estado, p.texto, p.cta, p.es_demo, p.link, p.resultado) == (
        "Reel demo 2", "programado", "Texto", "Escribinos", True, "https://instagram.com/p/x", "500 vistas")
    assert "obligatorio" in staff_client.post(url, {"idea": "", "estado": "idea"}).content.decode().lower()


def test_cambiar_estado_y_borrar(staff_client):
    p = pieza("A")
    r = staff_client.post(reverse("panel:pieza_estado", args=[p.pk]), {"estado": "borrador"}, **HX)
    p.refresh_from_db()
    assert p.estado == "borrador" and r.status_code == 200
    assert staff_client.post(reverse("panel:pieza_estado", args=[p.pk]), {"estado": "x"}, **HX).status_code == 400
    r = staff_client.post(reverse("panel:pieza_borrar", args=[p.pk]), **HX)
    assert not PiezaContenido.objects.exists() and "contenido" in r["HX-Redirect"]


def test_estrategia_tiene_las_secciones(staff_client):
    html = staff_client.get(reverse("panel:estrategia")).content.decode()
    for titulo in ["La base", "Sistema de contenido", "Calendario de arranque", "Cómo producir", "Voz y perfil",
                   "Medición", "Organización", "Para empezar"]:
        assert titulo in html
