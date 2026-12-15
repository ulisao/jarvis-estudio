from datetime import datetime
from decimal import Decimal

import pytest
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import RequestFactory
from freezegun import freeze_time

from core import costs
from core.contracts import BudgetExceeded
from core.costs.admin import ApiCostAdmin
from core.costs.models import ApiCost

pytestmark = pytest.mark.django_db

NO_HAIKU = ["anthropic:sonnet", "anthropic", "google_places", "vapi"]  # apify: solo su tope propio
MID_MONTH = "2026-09-15 12:00:00-03:00"


def gastar(total):
    """Registra `total` USD repartido entre proveedores."""
    total = Decimal(str(total))
    parte = (total / 3).quantize(Decimal("0.01"))
    costs.track("anthropic:haiku", "brief", parte)
    costs.track("google_places", "text search", parte)
    costs.track("vapi", "llamada", total - 2 * parte)
    assert costs.month_total() == total


# --- Criterio de aceptación: 8,99 / 9,00 / 9,99 / 10,00 ---------------------------


@freeze_time(MID_MONTH)
@pytest.mark.parametrize(
    "gastado, permitidos",
    [
        ("8.99", {"anthropic:haiku", "apify", "elevenlabs", *NO_HAIKU}),
        ("9.00", {"anthropic:haiku", "apify", "elevenlabs"}),
        ("9.99", {"anthropic:haiku", "apify", "elevenlabs"}),
        ("10.00", {"apify", "elevenlabs"}),
    ],
)
def test_escenarios_de_degradacion(gastado, permitidos):
    gastar(gastado)
    resultado = {key for key in costs.PROVIDER_KEYS if costs.allow(key, 0)}
    assert resultado == permitidos


@freeze_time(MID_MONTH)
def test_el_estimado_cuenta():
    gastar("8.99")
    assert costs.allow("anthropic:sonnet", "0.009")
    assert not costs.allow("anthropic:sonnet", "0.01")  # 9,00 >= 9
    assert costs.allow("anthropic:haiku", "1.00")  # 9,99 < 10
    assert not costs.allow("anthropic:haiku", "1.01")


@freeze_time(MID_MONTH)
def test_vapi_060_como_en_2v2():
    gastar("8.39")
    assert costs.allow("vapi", 0.60)
    costs.track("vapi", "llamada", "0.01")
    assert not costs.allow("vapi", 0.60)  # 8,40 + 0,60 = 9,00


@freeze_time(MID_MONTH)
def test_9_99_haiku_solo_con_estimado_chico():
    gastar("9.99")
    assert costs.allow("anthropic:haiku", "0.009")
    assert not costs.allow("anthropic:haiku", "0.01")


@freeze_time(MID_MONTH)
def test_patron_de_uso_con_budget_exceeded():
    gastar("10")
    with pytest.raises(BudgetExceeded):
        if not costs.allow("anthropic:haiku", "0.001"):
            raise BudgetExceeded("sin presupuesto")


# --- Mes calendario (Córdoba) -----------------------------------------------------


def test_mes_anterior_no_cuenta():
    with freeze_time("2026-08-20 12:00:00-03:00"):
        costs.track("anthropic:sonnet", "fabrica", "9.50")
        assert not costs.allow("anthropic:sonnet", 0)
    with freeze_time(MID_MONTH):
        assert costs.month_total() == Decimal("0")
        assert costs.allow("anthropic:sonnet", 0)
        assert costs.allow("vapi", "0.60")


def test_cambio_de_mes_en_hora_de_cordoba():
    # 31/08 23:30 en Córdoba = 01/09 02:30 UTC: todavía es agosto para el guard.
    with freeze_time("2026-09-01 02:30:00+00:00"):
        costs.track("vapi", "llamada", "9")
        assert costs.month_total() == Decimal("9")
        assert not costs.allow("vapi", 0)
    # 01/09 00:00 en Córdoba: arranca septiembre en cero.
    with freeze_time("2026-09-01 03:00:00+00:00"):
        assert costs.month_total() == Decimal("0")
        assert costs.allow("vapi", 0)
        costs.track("vapi", "llamada", "1")
    with freeze_time("2026-09-30 23:59:59-03:00"):
        assert costs.month_total() == Decimal("1")
    with freeze_time("2026-10-01 00:00:00-03:00"):
        assert costs.month_total() == Decimal("0")


def test_month_bounds_diciembre():
    start, end = costs.month_bounds(datetime.fromisoformat("2026-12-31T22:00:00-03:00"))
    assert (start.year, start.month, start.day) == (2026, 12, 1)
    assert (end.year, end.month, end.day) == (2027, 1, 1)


# --- track / month_by_provider ----------------------------------------------------


@freeze_time(MID_MONTH)
def test_month_by_provider():
    assert costs.month_by_provider() == {
        "anthropic": Decimal("0"),
        "google_places": Decimal("0"),
        "vapi": Decimal("0"),
        "apify": Decimal("0"),
        "elevenlabs": Decimal("0"),
    }
    costs.track("anthropic:haiku", "brief", "0.10")
    costs.track("anthropic:sonnet", "fabrica", "0.25")
    costs.track("vapi", "llamada", 0.6)
    by = costs.month_by_provider()
    assert by == {
        "anthropic": Decimal("0.35"),
        "google_places": Decimal("0"),
        "vapi": Decimal("0.6"),
        "apify": Decimal("0"),
        "elevenlabs": Decimal("0"),
    }
    assert all(isinstance(v, Decimal) for v in by.values())
    assert costs.month_total() == Decimal("0.95")


@freeze_time(MID_MONTH)
def test_apify_tiene_tope_propio_y_no_se_come_lo_de_anthropic(settings):
    settings.APIFY_TOPE_MENSUAL_USD = 5
    costs.track("apify", "maps_search", "4.99")
    assert not costs.allow("apify", "0.02")  # 5,01 >= 5
    assert costs.allow("apify", "0.009")
    assert costs.allow("anthropic:sonnet", "1")  # 5,99 < 9: el resto sigue para Anthropic
    assert costs.provider_cap("apify") == Decimal("5") and costs.provider_cap("anthropic") is None


@freeze_time(MID_MONTH)
def test_tope_de_apify_configurable(settings):
    settings.APIFY_TOPE_MENSUAL_USD = 2
    costs.track("apify", "maps_search", "1.5")
    assert not costs.allow("apify", "0.6")
    assert costs.allow("apify", "0.4")


@freeze_time(MID_MONTH)
def test_apify_no_reduce_el_margen_de_anthropic(settings):
    settings.APIFY_TOPE_MENSUAL_USD = 5
    costs.track("apify", "maps_search", "4.99")
    assert costs.month_total() == Decimal("4.99")  # se sigue informando
    assert costs.month_total_general() == Decimal("0")
    assert costs.allow("anthropic:sonnet", "8.99")  # los 9 enteros siguen siendo de Anthropic
    assert not costs.allow("anthropic:sonnet", "9")


@freeze_time(MID_MONTH)
def test_anthropic_agotado_no_frena_a_apify_bajo_su_tope(settings):
    settings.APIFY_TOPE_MENSUAL_USD = 5
    costs.track("anthropic:sonnet", "x", "9.99")
    assert not costs.allow("anthropic:sonnet", "0.02")
    assert costs.allow("apify", "0.5")
    costs.track("apify", "maps_search", "4.9")
    assert not costs.allow("apify", "0.2")  # su propio tope sigue mandando


@freeze_time(MID_MONTH)
def test_month_total_general_suma_todo_menos_los_proveedores_con_tope():
    costs.track("anthropic:haiku", "x", "1")
    costs.track("vapi", "x", "0.5")
    costs.track("apify", "x", "3")
    assert costs.month_total() == Decimal("4.5")
    assert costs.month_total_general() == Decimal("1.5")


@freeze_time(MID_MONTH)
def test_month_total_for_suma_solo_ese_concepto_del_mes():
    costs.track("anthropic:sonnet", "work_plan", "0.30")
    costs.track("anthropic:sonnet", "work_plan", "0.20")
    costs.track("anthropic:haiku", "brief", "1")
    with freeze_time("2026-08-20 12:00:00-03:00"):
        costs.track("anthropic:sonnet", "work_plan", "5")
    assert costs.month_total_for("work_plan") == Decimal("0.5")
    assert costs.month_total_for("otro") == Decimal("0")


@freeze_time(MID_MONTH)
def test_track_guarda_proveedor_base_y_modelo():
    c = costs.track("anthropic:sonnet", "generate_content", "0.012345678", input_tokens=10)
    c.refresh_from_db()
    assert c.proveedor == "anthropic"
    assert c.concepto == "generate_content"
    assert c.usd == Decimal("0.012346")
    assert c.metadata == {"modelo": "sonnet", "input_tokens": 10}
    g = costs.track("google_places", "text search", 0)
    assert g.proveedor == "google_places" and g.metadata == {}


def test_to_usd_convierte_con_cuidado():
    assert costs.to_usd(0.1) == Decimal("0.100000")
    assert str(costs.to_usd(0.1)) == "0.100000"
    assert costs.to_usd("1,5".replace(",", ".")) == Decimal("1.5")
    assert costs.to_usd(2) == Decimal("2")
    assert costs.to_usd(Decimal("0.0000005")) == Decimal("0.000001")
    for malo in [-1, "-0.01", "abc", float("nan"), float("inf"), True, None]:
        with pytest.raises(ValueError):
            costs.to_usd(malo)


@pytest.mark.parametrize("key", ["openai", "anthropic:opus", "Vapi", "", None])
def test_proveedor_desconocido(key):
    with pytest.raises(ValueError):
        costs.allow(key, 0)
    with pytest.raises(ValueError):
        costs.track(key, "x", 0)


def test_limit_for_usa_settings(settings):
    settings.MONTHLY_BUDGET_USD = 5.0
    settings.BUDGET_HARD_STOP_USD = 4.5
    assert costs.limit_for("anthropic:haiku") == Decimal("5")
    assert costs.limit_for("vapi") == Decimal("4.5")
    assert costs.limit_for("anthropic") == Decimal("4.5")


# --- Admin solo lectura -----------------------------------------------------------


def test_admin_registrado_solo_lectura():
    model_admin = admin.site._registry[ApiCost]
    assert isinstance(model_admin, ApiCostAdmin)
    user = get_user_model().objects.create_superuser("u", "u@example.invalid", "x")
    request = RequestFactory().get("/admin/")
    request.user = user
    obj = costs.track("vapi", "llamada", "0.5")
    assert model_admin.has_view_permission(request, obj)
    assert not model_admin.has_add_permission(request)
    assert not model_admin.has_change_permission(request, obj)
    assert not model_admin.has_delete_permission(request, obj)


def test_admin_changelist_responde(client):
    user = get_user_model().objects.create_superuser("u", "u@example.invalid", "x")
    client.force_login(user)
    costs.track("anthropic:haiku", "brief", "0.01")
    assert client.get("/admin/costs/apicost/").status_code == 200
    assert client.get("/admin/costs/apicost/add/").status_code == 403
