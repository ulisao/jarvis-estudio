import pytest
from django.urls import reverse

from apps.consultas.models import Consulta
from apps.estudio.models import PlanTrabajo

pytestmark = pytest.mark.django_db


@pytest.fixture
def consulta():
    return Consulta.objects.create(nombre="Marta", negocio="Kiosco Sol", necesidad="web",
                                   contacto="3472 123", detalle="Quiero una web", instagram="kiosco")


@pytest.fixture
def plan(consulta):
    return PlanTrabajo.objects.create(
        titulo="Plan — Kiosco", consulta=consulta,
        markdown="# Resumen\n\nTexto **fuerte** <script>x</script>\n\n```\nclaude 'hacé algo'\n```",
    )


def test_lista_muestra_estado_y_filtra(staff_client, consulta):
    Consulta.objects.create(nombre="Otro", contacto="1", estado="descartada")
    r = staff_client.get(reverse("panel:consultas"))
    assert "Marta" in r.content.decode() and "Otro" in r.content.decode()
    r = staff_client.get(reverse("panel:consultas"), {"estado": "nueva"})
    assert [c.nombre for c in r.context["consultas"]] == ["Marta"]


def test_ficha_con_plan_renderizado_seguro(staff_client, consulta, plan):
    html = staff_client.get(reverse("panel:consulta_detalle", args=[consulta.pk])).content.decode()
    assert "Kiosco Sol" in html and "Quiero una web" in html
    assert "<h1>Resumen</h1>" in html
    assert "<strong>fuerte</strong>" in html
    assert "<script>x</script>" not in html
    assert "data-copy" in html


def test_ficha_sin_plan_con_plan_url_externo(staff_client, consulta):
    consulta.plan_url = "https://notion.so/abc"
    consulta.save()
    html = staff_client.get(reverse("panel:consulta_detalle", args=[consulta.pk])).content.decode()
    assert "https://notion.so/abc" in html


def test_ficha_resuelve_plan_por_plan_url_del_panel(staff_client, consulta):
    p = PlanTrabajo.objects.create(titulo="Sin FK", markdown="# Hallado")
    consulta.plan_url = f"https://panel.ejemplo.com/panel/consultas/planes/{p.pk}/"
    consulta.save()
    html = staff_client.get(reverse("panel:consulta_detalle", args=[consulta.pk])).content.decode()
    assert "<h1>Hallado</h1>" in html


def test_ruta_del_plan(staff_client, plan):
    r = staff_client.get(f"/panel/consultas/planes/{plan.pk}/")
    assert r.status_code == 200 and "<h1>Resumen</h1>" in r.content.decode()


def test_plan_inexistente_404(staff_client):
    assert staff_client.get("/panel/consultas/planes/999/").status_code == 404


def test_editar_markdown_y_estado(staff_client, plan):
    r = staff_client.post(reverse("panel:plan_editar", args=[plan.pk]),
                          {"markdown": "# Nuevo\n\n- uno", "estado": "revisado"}, HTTP_HX_REQUEST="true")
    plan.refresh_from_db()
    assert r.status_code == 200
    assert plan.markdown.startswith("# Nuevo") and plan.estado == "revisado"
    assert "<h1>Nuevo</h1>" in r.content.decode() and "<html" not in r.content.decode()


def test_editar_estado_invalido(staff_client, plan):
    r = staff_client.post(reverse("panel:plan_editar", args=[plan.pk]), {"markdown": "x", "estado": "zzz"})
    plan.refresh_from_db()
    assert r.status_code == 400 and plan.estado == "nuevo"


def test_cambiar_estado_de_consulta(staff_client, consulta):
    r = staff_client.post(reverse("panel:consulta_estado", args=[consulta.pk]), {"estado": "contactada"},
                          HTTP_HX_REQUEST="true")
    consulta.refresh_from_db()
    assert r.status_code == 200 and consulta.estado == "contactada"
    assert staff_client.post(reverse("panel:consulta_estado", args=[consulta.pk]),
                             {"estado": "zzz"}).status_code == 400


def test_plan_requiere_staff(client, plan):
    assert client.get(f"/panel/consultas/planes/{plan.pk}/").status_code == 302
    assert client.post(reverse("panel:plan_editar", args=[plan.pk]), {"markdown": "x"}).status_code == 302
