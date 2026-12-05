from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.estudio.models import Movimiento
from apps.panel import charts

pytestmark = pytest.mark.django_db
HX = {"HTTP_HX_REQUEST": "true"}


def mov(concepto, tipo, monto, fecha, moneda="ARS", categoria=""):
    return Movimiento.objects.create(concepto=concepto, tipo=tipo, monto=Decimal(monto), moneda=moneda,
                                     fecha=fecha, categoria=categoria)


def test_totales_por_mes_y_moneda_sin_mezclar(staff_client):
    mov("Web", "ingreso", "100000", date(2026, 10, 3))
    mov("Hosting", "gasto", "30000", date(2026, 10, 5), categoria="Servidores")
    mov("Cliente USA", "ingreso", "500", date(2026, 10, 9), moneda="USD")
    mov("Septiembre", "ingreso", "999", date(2026, 9, 9))
    r = staff_client.get(reverse("panel:finanzas"), {"mes": "2026-10"})
    t = {x["moneda"]: x for x in r.context["totales"]}
    assert (t["ARS"]["ingresos"], t["ARS"]["gastos"], t["ARS"]["balance"]) == (100000, 30000, 70000)
    assert (t["USD"]["ingresos"], t["USD"]["gastos"], t["USD"]["balance"]) == (500, 0, 500)
    assert [m.concepto for m in r.context["movimientos"]] == ["Cliente USA", "Hosting", "Web"]


def test_mes_invalido_cae_en_el_actual_y_navegacion(staff_client):
    r = staff_client.get(reverse("panel:finanzas"), {"mes": "x"})
    assert r.status_code == 200
    r = staff_client.get(reverse("panel:finanzas"), {"mes": "2026-01"})
    assert r.context["anterior"] == "2025-12" and r.context["siguiente"] == "2026-02"


def test_grafico_seis_meses_en_ars(staff_client):
    mov("a", "ingreso", "100", date(2026, 10, 1))
    mov("b", "gasto", "40", date(2026, 8, 1))
    mov("usd", "ingreso", "9999", date(2026, 10, 1), moneda="USD")
    r = staff_client.get(reverse("panel:finanzas"), {"mes": "2026-10"})
    g = r.context["grafico"]
    assert [x["label"] for x in g["groups"]] == ["may", "jun", "jul", "ago", "sep", "oct"]
    assert g["groups"][-1]["ingreso"]["h"] > 0 and g["groups"][3]["gasto"]["h"] > 0
    assert g["groups"][0]["ingreso"]["h"] == 0 and g["max"] == 100
    assert "<svg" in r.content.decode()


def test_por_categoria(staff_client):
    mov("a", "gasto", "30", date(2026, 10, 1), categoria="Servidores")
    mov("b", "gasto", "10", date(2026, 10, 2), categoria="Servidores")
    mov("c", "gasto", "20", date(2026, 10, 3))
    r = staff_client.get(reverse("panel:finanzas"), {"mes": "2026-10"})
    cats = {c["categoria"]: c for c in r.context["categorias"]["ARS"]}
    assert cats["Servidores"]["total"] == 40 and cats["Servidores"]["pct"] == 67
    assert cats["Sin categoría"]["total"] == 20


def test_alta_rapida_htmx(staff_client):
    r = staff_client.post(reverse("panel:movimiento_crear"), {
        "concepto": "Café", "tipo": "gasto", "monto": "1500.50", "moneda": "ARS", "categoria": "Varios",
        "fecha": "2026-10-12", "mes": "2026-10"}, **HX)
    m = Movimiento.objects.get()
    assert (m.concepto, m.monto, m.fecha) == ("Café", Decimal("1500.50"), date(2026, 10, 12))
    assert "Café" in r.content.decode() and "<html" not in r.content.decode()


def test_alta_invalida(staff_client):
    r = staff_client.post(reverse("panel:movimiento_crear"),
                          {"concepto": "x", "tipo": "gasto", "monto": "abc", "moneda": "ARS", "fecha": "2026-10-12"}, **HX)
    assert not Movimiento.objects.exists() and r.status_code == 200 and "error" in r.content.decode().lower()


def test_editar_y_borrar(staff_client):
    m = mov("Web", "ingreso", "10", date(2026, 10, 3))
    url = reverse("panel:movimiento_editar", args=[m.pk])
    assert staff_client.get(url).status_code == 200
    r = staff_client.post(url, {"concepto": "Web 2", "tipo": "ingreso", "monto": "20", "moneda": "USD",
                                "fecha": "2026-10-04", "categoria": "", "notas": ""})
    m.refresh_from_db()
    assert r.status_code == 302 and (m.concepto, m.monto, m.moneda) == ("Web 2", 20, "USD")
    r = staff_client.post(reverse("panel:movimiento_borrar", args=[m.pk]), {"mes": "2026-10"}, **HX)
    assert not Movimiento.objects.exists() and "mes=2026-10" in r["HX-Redirect"]


def test_bars_geometria():
    g = charts.bars([("ene", 100, 50), ("feb", 0, 0)])
    a, b = g["groups"]
    assert a["ingreso"]["h"] > a["gasto"]["h"] > 0 and b["ingreso"]["h"] == 0
    assert g["max"] == 100
    assert charts.bars([])["groups"] == []
