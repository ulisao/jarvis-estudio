from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.consultas.models import Consulta
from apps.estudio.models import Compromiso, Idea, Movimiento, PiezaContenido, Tarea
from apps.leads.models import Lead
from core import costs

pytestmark = pytest.mark.django_db

PLACEHOLDERS = ["agenda", "proyectos", "ideas", "contactos", "finanzas", "contenido", "costos"]


def test_anonimo_redirige_al_login_del_admin(client):
    r = client.get(reverse("panel:inicio"))
    assert r.status_code == 302 and "/admin/login/" in r["Location"]


def test_no_staff_redirige(user_client):
    assert user_client.get(reverse("panel:inicio")).status_code == 302


@pytest.mark.parametrize("name", ["inicio", "leads", "consultas", *PLACEHOLDERS])
def test_todas_las_secciones_responden(staff_client, name):
    assert staff_client.get(reverse(f"panel:{name}")).status_code == 200


@pytest.mark.parametrize("name", PLACEHOLDERS)
def test_todas_las_secciones_estan_construidas(staff_client, name):
    """Desde 11.P3/11.P4 ya no queda ninguna sección con la página "Próximamente"."""
    assert "Próximamente" not in staff_client.get(reverse(f"panel:{name}")).content.decode()


def test_sidebar_tiene_navegacion_y_backoffice(staff_client):
    html = staff_client.get(reverse("panel:inicio")).content.decode()
    for label in ["Inicio", "Leads", "Consultas", "Agenda", "Proyectos", "Finanzas", "Contenido", "Costos"]:
        assert label in html
    for sacado in ('href="/panel/hoy/"', 'href="/panel/ideas/"', 'href="/panel/contactos/"'):  # 2026-12
        assert sacado not in html
    assert 'href="/admin/"' in html and "Backoffice" in html
    assert "htmx.min.js" in html


def test_kpi_leads_sugeridos_cuenta_sugeridos_y_mas_tarde_vencidos(staff_client):
    Lead.objects.create(nombre="A", status="sugerido")
    Lead.objects.create(nombre="B", status="mas_tarde", next_action_at=timezone.now() - timedelta(days=1))
    Lead.objects.create(nombre="C", status="mas_tarde", next_action_at=timezone.now() + timedelta(days=3))
    Lead.objects.create(nombre="D", status="nuevo")
    r = staff_client.get(reverse("panel:inicio"))
    assert r.context["kpis"]["leads_sugeridos"] == 2


def test_kpi_consultas_ultimos_7_dias(staff_client):
    Consulta.objects.create(nombre="x", contacto="1")
    viejo = Consulta.objects.create(nombre="y", contacto="2")
    Consulta.objects.filter(pk=viejo.pk).update(recibida=timezone.now() - timedelta(days=9))
    r = staff_client.get(reverse("panel:inicio"))
    assert r.context["kpis"]["consultas_7d"] == 1


def test_kpi_gasto_api_vs_tope(staff_client, settings):
    settings.MONTHLY_BUDGET_USD = "10"
    costs.track("anthropic:haiku", "test", "2.5")
    r = staff_client.get(reverse("panel:inicio"))
    k = r.context["kpis"]
    assert k["gasto_usd"] == Decimal("2.5")
    assert k["tope_usd"] == Decimal("10")
    assert k["gasto_pct"] == 25


def test_kpi_balance_del_mes_solo_ars(staff_client):
    hoy = timezone.localdate()
    Movimiento.objects.create(concepto="a", tipo="ingreso", monto=1000, fecha=hoy)
    Movimiento.objects.create(concepto="b", tipo="gasto", monto=300, fecha=hoy)
    Movimiento.objects.create(concepto="c", tipo="ingreso", monto=50, moneda="USD", fecha=hoy)
    Movimiento.objects.create(concepto="d", tipo="ingreso", monto=999, fecha=hoy.replace(day=1) - timedelta(days=1))
    r = staff_client.get(reverse("panel:inicio"))
    assert r.context["kpis"]["balance_ars"] == Decimal("700")


def test_agenda_de_hoy_y_tareas_por_vencer(staff_client):
    hoy = timezone.localdate()
    Tarea.objects.create(titulo="Tarea hoy", fecha=hoy)
    Tarea.objects.create(titulo="Tarea hecha", fecha=hoy, estado="hecha")
    Tarea.objects.create(titulo="Tarea en 3 dias", fecha=hoy + timedelta(days=3))
    Tarea.objects.create(titulo="Tarea lejana", fecha=hoy + timedelta(days=30))
    inicio = datetime.combine(hoy, datetime.min.time().replace(hour=10), ZoneInfo("America/Argentina/Cordoba"))
    Compromiso.objects.create(titulo="Reunion hoy", inicio=inicio)
    html = staff_client.get(reverse("panel:inicio")).content.decode()
    assert "Tarea hoy" in html and "Reunion hoy" in html
    assert "Tarea en 3 dias" in html
    assert "Tarea lejana" not in html and "Tarea hecha" not in html


def test_proxima_pieza_y_ultimas_consultas(staff_client):
    hoy = timezone.localdate()
    PiezaContenido.objects.create(idea="Pieza futura", fecha=hoy + timedelta(days=2), estado="programado")
    PiezaContenido.objects.create(idea="Pieza vieja", fecha=hoy - timedelta(days=2))
    Consulta.objects.create(nombre="Marta Gomez", contacto="1")
    html = staff_client.get(reverse("panel:inicio")).content.decode()
    assert "Pieza futura" in html and "Pieza vieja" not in html
    assert "Marta Gomez" in html


def test_sparklines_son_svg(staff_client):
    Consulta.objects.create(nombre="x", contacto="1")
    html = staff_client.get(reverse("panel:inicio")).content.decode()
    assert "<svg" in html and "<path" in html


def test_agenda_e_ideas_listan_items(staff_client):
    Idea.objects.create(titulo="Idea brillante")
    Tarea.objects.create(titulo="Pagar monotributo", fecha=timezone.localdate())
    assert "Idea brillante" in staff_client.get(reverse("panel:ideas")).content.decode()
    assert "Pagar monotributo" in staff_client.get(reverse("panel:agenda")).content.decode()


def test_rutas_exactas_que_usa_estudio(staff_client):
    assert reverse("panel:agenda") == "/panel/agenda/"
    assert reverse("panel:ideas") == "/panel/ideas/"
    assert reverse("panel:plan_detalle", args=[5]) == "/panel/consultas/planes/5/"


# --- búsqueda global ---------------------------------------------------------------


def test_busqueda_devuelve_parcial_con_resultados(staff_client):
    Lead.objects.create(nombre="Panaderia Sol", rubro="panaderia")
    Consulta.objects.create(nombre="Sol Perez", negocio="Kiosco", contacto="1")
    Tarea.objects.create(titulo="Llamar a Sol", fecha=date.today())
    Idea.objects.create(titulo="Solarium")
    from apps.estudio.models import Contacto

    Contacto.objects.create(nombre="Solana")
    r = staff_client.get(reverse("panel:buscar"), {"q": "sol"})
    html = r.content.decode()
    assert r.status_code == 200
    assert "<html" not in html
    for esperado in ["Panaderia Sol", "Sol Perez", "Llamar a Sol", "Solarium", "Solana"]:
        assert esperado in html


def test_busqueda_corta_o_vacia_no_busca(staff_client):
    Lead.objects.create(nombre="Panaderia Sol")
    html = staff_client.get(reverse("panel:buscar"), {"q": "s"}).content.decode()
    assert "Panaderia Sol" not in html


def test_busqueda_sin_resultados(staff_client):
    html = staff_client.get(reverse("panel:buscar"), {"q": "zzzzz"}).content.decode()
    assert "Sin resultados" in html


def test_busqueda_requiere_staff(client):
    assert client.get(reverse("panel:buscar"), {"q": "sol"}).status_code == 302
