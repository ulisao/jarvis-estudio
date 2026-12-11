"""Panel: Jarvis aprende de los descartes (leads) y de lo que no querés que mire el radar."""

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.leads.models import Lead, ReglaLead
from apps.marketing.models import CuentaReferencia, Ignorado, Tendencia

pytestmark = pytest.mark.django_db


def _lead(i, **kw):
    return Lead.objects.create(nombre=f"Pelu {i}", rubro="Peluquería", localidad=f"Pueblo {i}", score=70,
                               score_ia=70, status="sugerido", **kw)


def _descartar(client, lead, motivo="Rubro que no me sirve"):
    return client.post(reverse("panel:lead_descartar", args=[lead.pk]), {"motivo": motivo}, HTTP_HX_REQUEST="true")


def test_descartar_con_motivo_y_al_tercero_avisa_el_patron(staff_client):
    leads = [_lead(i) for i in range(3)]
    for lead in leads[:2]:
        r = _descartar(staff_client, lead)
        assert "Jarvis notó un patrón" not in r.content.decode()
    r = _descartar(staff_client, leads[2])
    html = r.content.decode()
    assert "Jarvis notó un patrón" in html and "Ya descartaste 3 de los leads de rubro Peluquería" in html
    leads[2].refresh_from_db()
    assert leads[2].descarte_motivo == "Rubro que no me sirve"
    assert ReglaLead.objects.get().estado == "propuesta"


def test_ficha_ofrece_motivos_de_descarte(staff_client):
    html = staff_client.get(reverse("panel:lead_detalle", args=[_lead(1).pk])).content.decode()
    assert 'list="motivos-descarte"' in html and "Cadena o franquicia" in html


def test_propuesta_en_bandeja_y_se_confirma_desde_ahi(staff_client):
    leads = [_lead(i) for i in range(3)]
    for lead in leads:
        _descartar(staff_client, lead)
    abierto = _lead(9)
    inicio = staff_client.get(reverse("panel:inicio")).context["bandeja"]
    item = next(i for i in inicio if i["texto"].startswith("Jarvis aprendió algo"))
    assert [a["accion"] for a in item["acciones"]] == ["regla_bloquear", "regla_bajar", "regla_seguir"]
    r = staff_client.post(reverse("panel:bandeja_accion"), {"accion": "regla_bloquear", "pk": item["acciones"][0]["pk"]},
                          follow=True)
    assert "no busco más los leads de rubro Peluquería" in r.content.decode()
    abierto.refresh_from_db()
    assert abierto.status == "descartado"
    assert not any(i["texto"].startswith("Jarvis aprendió algo")
                   for i in staff_client.get(reverse("panel:inicio")).context["bandeja"])


def test_pestana_lo_que_aprendio_y_deshacer(staff_client):
    regla = ReglaLead.objects.create(campo="rubro", valor="Peluquería", negativos=4, motivos=["Muy chico"])
    html = staff_client.get(reverse("panel:leads") + "?vista=aprendizaje").content.decode()
    assert "Para confirmar" in html and "Descartaste 4 de los leads de rubro Peluquería" in html
    lead = _lead(1)
    staff_client.post(reverse("panel:regla_decidir", args=[regla.pk]), {"estado": "bajar"})
    lead.refresh_from_db()
    assert lead.score == 45
    html = staff_client.get(reverse("panel:leads") + "?vista=aprendizaje").content.decode()
    assert "Reglas que ya usa" in html and "Baja 25 puntos a los leads de rubro Peluquería" in html
    staff_client.post(reverse("panel:regla_decidir", args=[regla.pk]), {"estado": "rechazada"})
    lead.refresh_from_db()
    assert lead.score == 70
    assert staff_client.post(reverse("panel:regla_decidir", args=[regla.pk]), {"estado": "x"}).status_code == 400


def test_regla_requiere_staff(client):
    regla = ReglaLead.objects.create(campo="rubro", valor="Peluquería")
    assert client.post(reverse("panel:regla_decidir", args=[regla.pk]), {"estado": "bloquear"}).status_code == 302
    regla.refresh_from_db()
    assert regla.estado == "propuesta"


# --- Radar ------------------------------------------------------------------------------------------


def test_radar_dejar_de_mirar_y_volver(staff_client):
    c = CuentaReferencia.objects.create(usuario="otra")
    url = reverse("panel:radar_aprender")
    staff_client.post(url, {"que": "pausar", "pk": c.pk, "motivo": "No es del rubro"})
    c.refresh_from_db()
    assert not c.activa
    html = staff_client.get(reverse("panel:marketing_radar")).content.decode()
    assert "Volver a mirar" in html
    staff_client.post(url, {"que": "reactivar", "pk": c.pk})
    c.refresh_from_db()
    assert c.activa


def test_radar_ignorar_cuenta_viral_y_proponer_hashtag(staff_client):
    semana = timezone.localdate()
    Tendencia.objects.create(semana=semana, tipo="reel", cuenta="recetas", fuente="#cocina", url="https://x/1")
    url = reverse("panel:radar_aprender")
    html = staff_client.get(reverse("panel:marketing_radar")).content.decode()
    assert "No es de mi rubro" in html
    staff_client.post(url, {"que": "cuenta", "valor": "recetas", "fuente": "#cocina"})
    assert "recetas" not in [t.cuenta for t in staff_client.get(reverse("panel:marketing_radar")).context["tendencias"]]
    for c in ("b", "c"):
        staff_client.post(url, {"que": "cuenta", "valor": c, "fuente": "#cocina"})
    html = staff_client.get(reverse("panel:marketing_radar")).content.decode()
    assert "Dejar de buscar #cocina" in html
    assert any("#cocina" in i["texto"] for i in staff_client.get(reverse("panel:inicio")).context["bandeja"])
    staff_client.post(url, {"que": "hashtag", "valor": "cocina"})
    assert Ignorado.objects.filter(tipo="hashtag", valor="cocina").exists()
    obj = Ignorado.objects.get(tipo="cuenta", valor="recetas")
    staff_client.post(url, {"que": "deshacer", "pk": obj.pk})
    assert not Ignorado.objects.filter(pk=obj.pk).exists()
    assert staff_client.post(url, {"que": "otra"}).status_code == 400
