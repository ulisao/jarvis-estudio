import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
import respx
from django.contrib.admin.sites import site
from django.db import IntegrityError, transaction
from freezegun import freeze_time

from core import costs
from core.contracts import BudgetExceeded, LeadStatus, registry
from core.contracts.types import LeadScore, ServiceKind
from core.costs.models import ApiCost

from apps.leads import places
from apps.leads.models import Lead, SearchTarget
from apps.leads.repository import DjangoLeadRepository

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "places_text_search.json").read_text("utf-8"))
DETAILS_ID = "ChIJFicticio_Ferreteria01"
DETAILS_URL = f"https://places.googleapis.com/v1/places/{DETAILS_ID}"


@pytest.fixture(autouse=True)
def places_key(settings):
    settings.GOOGLE_PLACES_KEY = "test-key-ficticia"
    settings.PLACES_MONTHLY_REQUEST_LIMIT = 900


@pytest.fixture
def real_repo(db):
    repo = DjangoLeadRepository()
    with registry.override("lead_repository", repo):
        yield repo


@pytest.fixture
def google():
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as mock:
        mock.search = mock.post(places.SEARCH_URL).mock(return_value=httpx.Response(200, json=FIXTURE))
        yield mock


@pytest.fixture
def target(db):
    return SearchTarget.objects.get(rubro="ferretería", localidad="Marcos Juárez, Córdoba")


def _sent(route, i=-1):
    return route.calls[i].request


# --- Criterio de aceptación -----------------------------------------------------


def test_fixture_crea_leads_sin_duplicar_al_correr_dos_veces(real_repo, google, target):
    primera = places.run_search(target)
    assert len(primera) == 3
    assert Lead.objects.count() == 3

    # Entre corridas, la IA puntúa y Ulises decide: no se tiene que pisar.
    tornillo = Lead.objects.get(place_id="ChIJFicticio_Ferreteria01")
    real_repo.save_score(tornillo.pk, LeadScore(tornillo.pk, 80, "web vieja", ServiceKind.LANDING))
    real_repo.set_status(tornillo.pk, LeadStatus.CONTACTAR)

    segunda = places.run_search(target)
    assert Lead.objects.count() == 3
    assert sorted(lead.id for lead in segunda) == sorted(lead.id for lead in primera)
    tornillo.refresh_from_db()
    assert (tornillo.status, tornillo.score) == ("contactar", 80)
    assert google.search.call_count == 2


def test_mapea_campos_de_places_a_lead(real_repo, google, target):
    places.run_search(target)
    lead = Lead.objects.get(place_id="ChIJFicticio_Ferreteria01")
    assert lead.nombre == "Ferretería El Tornillo"
    assert lead.direccion.startswith("Av. San Martín 1234")
    assert lead.telefono == "03472 42-1234"
    assert lead.telefono_normalizado == "3472421234"
    assert lead.web == "http://ferreteriaeltornillo.example/"
    assert (lead.rating, lead.user_rating_count) == (4.6, 87)
    assert "hardware_store" in lead.types
    assert (lead.rubro, lead.localidad) == ("ferretería", "Marcos Juárez, Córdoba")
    assert lead.status == "nuevo" and lead.source == "places"
    assert lead.refreshed_at is not None

    sin_web = Lead.objects.get(place_id="ChIJFicticio_Ferreteria03")
    assert (sin_web.telefono, sin_web.web, sin_web.rating, sin_web.user_rating_count) == ("", "", None, None)

    target.refresh_from_db()
    assert target.last_results == 3 and target.last_run_at is not None


# --- Request ------------------------------------------------------------------


def test_request_usa_field_mask_minima_y_body(db, google):
    result = places.search("ferretería", "Marcos Juárez, Córdoba")
    assert [p.place_id for p in result][:1] == ["ChIJFicticio_Ferreteria01"]
    request = _sent(google.search)
    assert request.headers["X-Goog-Api-Key"] == "test-key-ficticia"
    assert request.headers["X-Goog-FieldMask"] == (
        "places.id,places.displayName,places.formattedAddress,places.nationalPhoneNumber,"
        "places.websiteUri,places.rating,places.userRatingCount,places.types"
    )
    assert "photos" not in request.headers["X-Goog-FieldMask"]
    assert "reviews" not in request.headers["X-Goog-FieldMask"]
    assert json.loads(request.content) == {
        "textQuery": "ferretería en Marcos Juárez, Córdoba",
        "languageCode": "es",
        "regionCode": "AR",
    }


def test_respuesta_vacia_devuelve_lista_vacia(db):
    with respx.mock() as mock:
        mock.post(places.SEARCH_URL).mock(return_value=httpx.Response(200, json={}))
        assert places.search("ropa", "Saira, Córdoba") == []
    assert places.requests_this_month() == 1


def test_paginacion_cuenta_cada_pagina(db):
    page1 = {"places": FIXTURE["places"][:2], "nextPageToken": "tok-2"}
    page2 = {"places": FIXTURE["places"][1:]}  # repite uno: se deduplica
    with respx.mock() as mock:
        route = mock.post(places.SEARCH_URL).mock(
            side_effect=[httpx.Response(200, json=page1), httpx.Response(200, json=page2)]
        )
        result = places.PlacesClient(max_pages=3).search("ferretería", "Leones, Córdoba")
    assert len(result) == 3
    assert route.call_count == 2
    assert _sent(route, 0).headers["X-Goog-FieldMask"].endswith(",nextPageToken")
    assert json.loads(_sent(route, 1).content)["pageToken"] == "tok-2"
    assert places.requests_this_month() == 2


def test_error_http_levanta_places_error_y_cuenta(db):
    with respx.mock() as mock:
        mock.post(places.SEARCH_URL).mock(return_value=httpx.Response(403, json={"error": {"status": "PERMISSION_DENIED"}}))
        with pytest.raises(places.PlacesError, match="403"):
            places.search("ropa", "Leones, Córdoba")
    assert places.requests_this_month() == 1


# --- Contador y presupuesto --------------------------------------------------


def test_cada_request_se_registra_en_costs_con_usd_cero(db, google):
    places.search("ropa", "Leones, Córdoba")
    row = ApiCost.objects.get()
    assert row.proveedor == "google_places"
    assert row.concepto == "text_search"
    assert row.usd == 0
    assert row.metadata["requests"] == 1
    assert row.metadata["sku"] == places.SKU_TEXT_SEARCH
    assert costs.month_by_provider()["google_places"] == 0


def test_cupo_mensual_agotado_no_hace_requests(db, google, settings):
    settings.PLACES_MONTHLY_REQUEST_LIMIT = 2
    places.search("ropa", "Leones, Córdoba")
    places.search("ropa", "Leones, Córdoba")
    with pytest.raises(places.PlacesQuotaExceeded):
        places.search("ropa", "Leones, Córdoba")
    assert google.search.call_count == 2
    assert places.remaining_requests() == 0


def test_cupo_por_defecto_es_900(db, google, settings):
    del settings.PLACES_MONTHLY_REQUEST_LIMIT
    assert places.monthly_limit() == 900
    ApiCost.objects.bulk_create(
        ApiCost(proveedor="google_places", concepto="text_search", usd=0, metadata={"requests": 1})
        for _ in range(900)
    )
    with pytest.raises(places.PlacesQuotaExceeded):
        places.search("ropa", "Leones, Córdoba")
    assert not google.search.called


def test_el_contador_se_reinicia_cada_mes_de_cordoba(db, google, settings):
    settings.PLACES_MONTHLY_REQUEST_LIMIT = 1
    # 31/8 22:00 en Córdoba = 1/9 01:00 UTC: cuenta para agosto.
    with freeze_time(datetime(2026, 9, 1, 1, 0, tzinfo=timezone.utc)):
        places.search("ropa", "Leones, Córdoba")
        assert places.requests_this_month() == 1
    with freeze_time(datetime(2026, 9, 1, 4, 0, tzinfo=timezone.utc)):  # 1/9 01:00 Córdoba
        assert places.requests_this_month() == 0
        places.search("ropa", "Leones, Córdoba")
    assert google.search.call_count == 2


def test_costs_allow_en_false_no_hace_request(db, google):
    costs.track("anthropic:sonnet", "gasto previo", 9)
    with pytest.raises(places.PlacesQuotaExceeded) as exc:
        places.search("ropa", "Leones, Córdoba")
    assert isinstance(exc.value, BudgetExceeded)
    assert not google.search.called


def test_sin_clave_no_hace_request(db, google, settings):
    settings.GOOGLE_PLACES_KEY = ""
    with pytest.raises(places.PlacesNotConfigured):
        places.search("ropa", "Leones, Córdoba")
    assert not google.search.called
    assert ApiCost.objects.count() == 0


def test_run_targets_corta_al_agotar_cupo(real_repo, google, settings):
    settings.PLACES_MONTHLY_REQUEST_LIMIT = 1
    targets = SearchTarget.objects.filter(localidad="Leones, Córdoba")[:3]
    leads = places.run_targets(targets)
    assert len(leads) == 3
    assert google.search.call_count == 1


# --- Place Details (refresco de 1.D4) -----------------------------------------


def test_get_place_y_refresh_place(real_repo, google, target):
    places.run_search(target)
    detalle = dict(FIXTURE["places"][0], nationalPhoneNumber="03472 40-0000", rating=4.8)
    with respx.mock() as mock:
        route = mock.get(DETAILS_URL).mock(return_value=httpx.Response(200, json=detalle))
        lead = places.refresh_place(DETAILS_ID)
    request = _sent(route)
    assert request.headers["X-Goog-FieldMask"] == (
        "id,displayName,formattedAddress,nationalPhoneNumber,websiteUri,rating,userRatingCount,types"
    )
    assert request.url.params["languageCode"] == "es"
    assert lead.telefono == "03472 40-0000" and lead.rating == 4.8
    assert (lead.rubro, lead.localidad) == ("ferretería", "Marcos Juárez, Córdoba")
    assert Lead.objects.count() == 3
    row = ApiCost.objects.filter(concepto="place_details").get()
    assert row.metadata["sku"] == places.SKU_DETAILS
    assert places.requests_this_month() == 2


def test_get_place_404_devuelve_none(db):
    with respx.mock() as mock:
        mock.get(DETAILS_URL).mock(return_value=httpx.Response(404, json={"error": {"status": "NOT_FOUND"}}))
        assert places.get_place(DETAILS_ID) is None
        assert places.refresh_place(DETAILS_ID, repo=DjangoLeadRepository()) is None
    assert places.requests_this_month() == 2


# --- SearchTarget -------------------------------------------------------------


def test_semilla_de_search_targets(db):
    localidades = set(SearchTarget.objects.values_list("localidad", flat=True))
    assert "Marcos Juárez, Córdoba" in localidades and len(localidades) == 6
    assert all(loc.endswith(", Córdoba") for loc in localidades)
    activos = SearchTarget.objects.filter(activo=True)
    assert activos.count() == 66
    assert set(activos.values_list("rubro", flat=True)) == {
        "gastronomía", "ropa", "cosméticos", "gimnasio", "estudio de abogados",
        "inmobiliaria", "estudio de arquitectura", "bazar", "suplementos deportivos",
        "regalería", "mueblería",
    }
    inactivos = SearchTarget.objects.filter(activo=False)
    assert inactivos.count() == 24
    assert set(inactivos.values_list("rubro", flat=True)) == {
        "ferretería", "estética", "veterinaria", "taller mecánico",
    }


def test_search_target_unico_por_rubro_y_localidad(db):
    with pytest.raises(IntegrityError), transaction.atomic():
        SearchTarget.objects.create(rubro="ropa", localidad="Leones, Córdoba")
    assert str(SearchTarget(rubro="ropa", localidad="Leones, Córdoba")) == "ropa en Leones, Córdoba"


def test_search_target_en_el_admin(admin_client):
    assert SearchTarget in site._registry
    response = admin_client.get("/admin/leads/searchtarget/")
    assert response.status_code == 200
    assert "Marcos Juárez, Córdoba" in response.content.decode()
