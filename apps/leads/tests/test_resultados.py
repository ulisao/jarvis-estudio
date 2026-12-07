"""Resultado de visitas, aprendizaje y ruta de visitas (2026-12)."""

from urllib.parse import parse_qs, urlsplit

import pytest
from django.urls import reverse

from apps.leads import resultados
from apps.leads.models import Interaction, Lead

pytestmark = pytest.mark.django_db


def _lead(nombre, **kw):
    kw.setdefault("status", "contactar")
    return Lead.objects.create(nombre=nombre, **kw)


@pytest.mark.parametrize("res,estado", [("interesado", "reunion"), ("cerro", "cliente"),
                                        ("no_interesa", "descartado"), ("no_estaba", "contactar")])
def test_registrar_mueve_el_estado_y_deja_historial(res, estado):
    lead = _lead("Kiosco", status="sugerido")
    resultados.registrar(lead, res, "Muy caro")
    lead.refresh_from_db()
    assert lead.status == estado and lead.resultado == res and lead.resultado_en
    i = Interaction.objects.get(lead=lead)
    assert i.kind == "contacto" and "Muy caro" in i.text and i.extra["resultado"] == res


def test_resultado_invalido():
    with pytest.raises(ValueError):
        resultados.registrar(_lead("X"), "borrar")


def test_aprendizaje_tasas_por_rubro_y_puntaje():
    for i, (rubro, score, res) in enumerate([("rotisería", 85, "cerro"), ("rotisería", 82, "interesado"),
                                             ("ropa", 55, "no_interesa"), ("ropa", 65, "no_interesa"),
                                             ("ropa", 90, "no_estaba")]):
        resultados.registrar(_lead(f"L{i}", rubro=rubro, score=score), res, "Ya tiene quien le haga" if res == "no_interesa" else "")
    a = resultados.aprendizaje()
    assert a["visitas"] == 4 and a["interes"] == 2 and a["cerrados"] == 1 and a["tasa"] == 50  # "no estaba" no cuenta
    rubros = {f["nombre"]: f["tasa"] for f in a["por_rubro"]}
    assert rubros == {"rotisería": 100, "ropa": 0}
    assert {f["nombre"]: f["tasa"] for f in a["por_puntaje"]}["80 o más"] == 100
    assert a["motivos_no"] == [("Ya tiene quien le haga", 2)]


def test_ruta_prioriza_contactar_y_arma_link_de_maps():
    _lead("Sugerido alto", status="sugerido", score=95, localidad="Leones", direccion="San Martín 100", place_id="p1")
    _lead("A contactar", status="contactar", score=60, localidad="Leones", direccion="Belgrano 5", place_id="p2")
    _lead("Otro pueblo", status="contactar", score=99, localidad="Marcos Juárez")
    _lead("Descartado", status="descartado", score=99, localidad="Leones")
    r = resultados.ruta("Leones")
    assert [l.nombre for l in r["paradas"]] == ["A contactar", "Sugerido alto"]
    q = parse_qs(urlsplit(r["link"]).query)
    assert r["link"].startswith("https://www.google.com/maps/dir/?")
    assert q["api"] == ["1"] and q["destination"] == ["Sugerido alto, San Martín 100, Leones"]
    assert q["destination_place_id"] == ["p1"] and q["waypoints"] == ["A contactar, Belgrano 5, Leones"]
    assert q["waypoint_place_ids"] == ["p2"] and "origin" not in q
    assert dict(resultados.localidades()) == {"Leones": 2, "Marcos Juárez": 1}


def test_ruta_tope_de_paradas():
    for i in range(14):
        _lead(f"L{i}", localidad="Leones", score=i)
    assert len(resultados.ruta("Leones")["paradas"]) == resultados.MAX_PARADAS


def test_panel_ficha_y_ruta(admin_client):
    staff_client = admin_client
    lead = _lead("Panadería Sol", localidad="Leones", score=80)
    html = staff_client.get(reverse("panel:lead_detalle", args=[lead.pk])).content.decode()
    assert "¿Cómo te fue?" in html and "Le interesó" in html
    html = staff_client.get(reverse("panel:leads"), {"vista": "ruta"}).content.decode()
    assert "Abrir ruta en Google Maps" in html and "Panadería Sol" in html and "Qué funciona" in html
    volver = reverse("panel:leads") + "?vista=ruta"
    r = staff_client.post(reverse("panel:lead_resultado", args=[lead.pk]), {"resultado": "interesado", "volver": volver})
    assert r.status_code == 302 and r["Location"] == volver
    lead.refresh_from_db()
    assert lead.status == "reunion"
    html = staff_client.get(volver).content.decode()
    assert "1 de 1 visitas" in html
    assert staff_client.post(reverse("panel:lead_resultado", args=[lead.pk]), {"resultado": "x"}).status_code == 400
    r = staff_client.post(reverse("panel:lead_resultado", args=[lead.pk]), {"resultado": "cerro", "volver": "https://evil.com"})
    assert r.status_code == 200  # sin redirect a otro sitio: devuelve la ficha
