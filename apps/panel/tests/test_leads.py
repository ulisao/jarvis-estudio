import pytest
from django.urls import reverse

from apps.leads.models import Interaction, Lead

pytestmark = pytest.mark.django_db


@pytest.fixture
def leads():
    a = Lead.objects.create(nombre="Alfa", status="sugerido", rubro="panaderia", score=85,
                            servicio_sugerido="landing", motivo="No tiene web", telefono="3472 111",
                            web="", instagram="alfa")
    b = Lead.objects.create(nombre="Beta", status="contactado", rubro="gimnasio", score=40,
                            servicio_sugerido="bot_whatsapp")
    c = Lead.objects.create(nombre="Gamma", status="nuevo", rubro="panaderia", score=None)
    return a, b, c


def test_tablero_agrupa_por_estado(staff_client, leads):
    r = staff_client.get(reverse("panel:leads"))
    html = r.content.decode()
    assert r.status_code == 200
    assert "Alfa" in html and "Beta" in html and "Gamma" in html
    cols = {c["status"]: c for c in r.context["columnas"]}
    assert [l.nombre for l in cols["sugerido"]["leads"]] == ["Alfa"]
    assert cols["descartado"]["total"] == 0


def test_tabla_filtra_por_rubro_score_y_servicio(staff_client, leads):
    url = reverse("panel:leads")
    r = staff_client.get(url, {"vista": "tabla", "rubro": "panaderia"})
    assert {l.nombre for l in r.context["leads"]} == {"Alfa", "Gamma"}
    r = staff_client.get(url, {"vista": "tabla", "score_min": "50"})
    assert {l.nombre for l in r.context["leads"]} == {"Alfa"}
    r = staff_client.get(url, {"vista": "tabla", "score_max": "50"})
    assert {l.nombre for l in r.context["leads"]} == {"Beta"}
    r = staff_client.get(url, {"vista": "tabla", "servicio": "bot_whatsapp"})
    assert {l.nombre for l in r.context["leads"]} == {"Beta"}


def test_filtros_invalidos_no_rompen(staff_client, leads):
    r = staff_client.get(reverse("panel:leads"), {"vista": "tabla", "score_min": "abc"})
    assert r.status_code == 200 and len(r.context["leads"]) == 3


def test_ficha_muestra_datos(staff_client, leads):
    a, *_ = leads
    Interaction.objects.create(lead=a, kind="nota", text="Hablé con el dueño")
    html = staff_client.get(reverse("panel:lead_detalle", args=[a.pk])).content.decode()
    for esperado in ["Alfa", "85", "No tiene web", "3472 111", "Hablé con el dueño"]:
        assert esperado in html


def test_ficha_inexistente_404(staff_client):
    assert staff_client.get(reverse("panel:lead_detalle", args=[999])).status_code == 404


def test_cambiar_estado_htmx_registra_interaccion(staff_client, leads):
    a, *_ = leads
    r = staff_client.post(reverse("panel:lead_estado", args=[a.pk]), {"status": "contactar"},
                          HTTP_HX_REQUEST="true")
    a.refresh_from_db()
    assert r.status_code == 200 and a.status == "contactar"
    assert Interaction.objects.filter(lead=a, kind="estado").count() == 1
    assert "<html" not in r.content.decode()


def test_estado_invalido_se_rechaza(staff_client, leads):
    a, *_ = leads
    r = staff_client.post(reverse("panel:lead_estado", args=[a.pk]), {"status": "inventado"})
    a.refresh_from_db()
    assert r.status_code == 400 and a.status == "sugerido"


def test_descartar(staff_client, leads):
    a, *_ = leads
    staff_client.post(reverse("panel:lead_descartar", args=[a.pk]), HTTP_HX_REQUEST="true")
    a.refresh_from_db()
    assert a.status == "descartado"


def test_agregar_nota_crea_interaccion(staff_client, leads):
    a, *_ = leads
    r = staff_client.post(reverse("panel:lead_nota", args=[a.pk]), {"texto": "Volver a llamar"},
                          HTTP_HX_REQUEST="true")
    assert r.status_code == 200
    assert Interaction.objects.filter(lead=a, kind="nota", text="Volver a llamar").exists()
    assert "Volver a llamar" in r.content.decode()


def test_nota_vacia_no_crea(staff_client, leads):
    a, *_ = leads
    r = staff_client.post(reverse("panel:lead_nota", args=[a.pk]), {"texto": "  "})
    assert r.status_code == 400 and not Interaction.objects.filter(lead=a).exists()


def test_acciones_solo_post(staff_client, leads):
    a, *_ = leads
    assert staff_client.get(reverse("panel:lead_descartar", args=[a.pk])).status_code == 405


def test_acciones_requieren_staff(client, leads):
    a, *_ = leads
    assert client.post(reverse("panel:lead_descartar", args=[a.pk])).status_code == 302
    a.refresh_from_db()
    assert a.status == "sugerido"


def test_rubros_del_filtro_sin_repetidos(staff_client):
    # El orden por defecto (score, id) se metía en el DISTINCT y repetía rubros.
    from apps.leads.models import Lead

    Lead.objects.create(nombre="A", rubro="Ferretería", score=90)
    Lead.objects.create(nombre="B", rubro="Ferretería", score=40)
    Lead.objects.create(nombre="C", rubro="Bazar", score=70)
    r = staff_client.get(reverse("panel:leads"))
    assert r.context["rubros"] == ["Bazar", "Ferretería"]
