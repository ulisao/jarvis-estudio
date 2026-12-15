from decimal import Decimal

import pytest
from django.urls import reverse

from core import costs

pytestmark = pytest.mark.django_db


def test_costos_del_mes_por_proveedor_contra_limites(staff_client, settings):
    settings.MONTHLY_BUDGET_USD = "10"
    settings.BUDGET_HARD_STOP_USD = "9"
    costs.track("anthropic:haiku", "score_leads", "1.50")
    costs.track("anthropic:sonnet", "plan", "0.50")
    costs.track("google_places", "busqueda", "2")
    r = staff_client.get(reverse("panel:costos"))
    filas = {f["proveedor"]: f for f in r.context["filas"]}
    assert filas["anthropic"]["gasto"] == Decimal("2.0") and filas["google_places"]["gasto"] == Decimal("2")
    assert set(filas) == {"anthropic", "google_places", "apify", "elevenlabs"}  # Vapi (voz eliminada) solo si quedó gasto
    assert filas["google_places"]["limite"] == Decimal("9") and filas["google_places"]["pct"] == 22
    assert r.context["total"] == Decimal("4.0") and r.context["tope"] == Decimal("10")
    assert r.context["pct"] == 40
    html = r.content.decode()
    assert "score_leads" in html and "google_places" in html


def test_costos_sin_gasto(staff_client):
    r = staff_client.get(reverse("panel:costos"))
    assert r.status_code == 200 and r.context["total"] == 0 and r.context["pct"] == 0
