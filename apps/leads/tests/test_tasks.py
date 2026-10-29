"""Tests de 1.D4 (`prospect_weekly`): Places y webs mockeados con respx, sin red real."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
import respx
from django.core.cache import cache
from django.utils import timezone as dj_tz
from freezegun import freeze_time

from core.contracts import LeadStatus, registry
from core.contracts.fakes import FakeNotifier
from core.contracts.types import InteractionKind

from apps.leads import places, tasks
from apps.leads.models import Interaction, Lead, SearchTarget
from apps.leads.repository import DjangoLeadRepository

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "places_text_search.json").read_text("utf-8"))
ROPA = {
    "places": [
        {
            "id": "ChIJFicticio_Ropa01",
            "types": ["clothing_store", "store"],
            "nationalPhoneNumber": "03472 49-0001",
            "formattedAddress": "San Martín 100, Leones, Córdoba, Argentina",
            "rating": 4.9,
            "userRatingCount": 12,
            "websiteUri": "https://ropa-leones.example/",
            "displayName": {"text": "Tienda Leones", "languageCode": "es"},
        }
    ]
}
RESPONSES = {
    "ferretería en Marcos Juárez, Córdoba": FIXTURE,
    "ropa en Leones, Córdoba": ROPA,
}
NOW = datetime(2026, 9, 27, 5, 0, tzinfo=timezone.utc)  # domingo 02:00 en Córdoba
OLD_ID = "ChIJFicticio_Viejo01"
PAGE = '<html><head><meta name="viewport" content="width=device-width"></head><body>hola</body></html>'


def _search(request):
    query = json.loads(request.content)["textQuery"]
    return httpx.Response(200, json=RESPONSES.get(query, {}))


def _details_url(place_id):
    return places.DETAILS_URL.format(place_id=place_id)


@pytest.fixture(autouse=True)
def setup(db, settings):
    settings.LEADS_SOURCE = "places"
    settings.GOOGLE_PLACES_KEY = "test-key-ficticia"
    settings.PLACES_MONTHLY_REQUEST_LIMIT = 900
    SearchTarget.objects.update(activo=False)
    SearchTarget.objects.filter(rubro="ferretería", localidad="Marcos Juárez, Córdoba").update(activo=True)
    SearchTarget.objects.filter(rubro="ropa", localidad="Leones, Córdoba").update(activo=True)
    assert SearchTarget.objects.filter(activo=True).count() == 2
    cache.clear()
    with registry.override("notifier", FakeNotifier()) as notifier, freeze_time(NOW):
        yield notifier
    cache.clear()


@pytest.fixture
def google():
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as mock:
        mock.search = mock.post(places.SEARCH_URL).mock(side_effect=_search)
        mock.tornillo = mock.get("http://ferreteriaeltornillo.example/").mock(
            return_value=httpx.Response(200, html=PAGE)
        )
        mock.ropa = mock.get("https://ropa-leones.example/").mock(return_value=httpx.Response(200, html=PAGE))
        yield mock


def _stale_lead(place_id=OLD_ID, status=LeadStatus.NUEVO, days=31, **extra):
    return Lead.objects.create(
        nombre="Viejo",
        place_id=place_id,
        status=status.value,
        rubro="gimnasio",
        localidad="Saira, Córdoba",
        rating=4.0,
        user_rating_count=10,
        types=["gym"],
        refreshed_at=dj_tz.now() - timedelta(days=days),
        **extra,
    )


# --- Criterio de aceptación -----------------------------------------------------


def test_corrida_completa_e_idempotente(google, setup):
    primera = tasks.prospect_weekly()
    assert primera["busquedas"] == primera["busquedas_total"] == 2
    assert primera["leads_nuevos"] == 4
    assert primera["chequeados"] == 4
    assert (primera["refrescados"], primera["cortado"], primera["errores"]) == (0, None, [])
    assert primera["places_restantes"] == 900 - 2
    assert Lead.objects.count() == 4
    assert set(Lead.objects.values_list("status", flat=True)) == {"nuevo"}
    assert all(lead.web_check.get("checked_at") for lead in Lead.objects.all())
    tornillo = Lead.objects.get(place_id="ChIJFicticio_Ferreteria01")
    assert tornillo.web_check["status"] == 200 and tornillo.web_check["viewport"] is True
    assert Lead.objects.get(place_id="ChIJFicticio_Ferreteria03").web_check["exists"] is False

    # Entre corridas Ulises trabaja los leads: la segunda no los pisa.
    repo = DjangoLeadRepository()
    repo.set_status(tornillo.pk, LeadStatus.CONTACTADO)
    tuerca = Lead.objects.get(place_id="ChIJFicticio_Ferreteria02")
    repo.set_status(tuerca.pk, LeadStatus.DESCARTADO)
    ropa = Lead.objects.get(place_id="ChIJFicticio_Ropa01")
    repo.set_status(ropa.pk, LeadStatus.CLIENTE)
    ids = sorted(Lead.objects.values_list("id", flat=True))

    segunda = tasks.prospect_weekly()
    assert segunda["busquedas"] == 2
    assert (segunda["leads_nuevos"], segunda["refrescados"], segunda["chequeados"]) == (0, 0, 0)
    assert sorted(Lead.objects.values_list("id", flat=True)) == ids
    statuses = dict(Lead.objects.values_list("place_id", "status"))
    assert statuses == {
        "ChIJFicticio_Ferreteria01": "contactado",
        "ChIJFicticio_Ferreteria02": "descartado",
        "ChIJFicticio_Ferreteria03": "nuevo",
        "ChIJFicticio_Ropa01": "cliente",
    }
    assert google.tornillo.call_count == 1 and google.ropa.call_count == 1
    assert google.search.call_count == 4
    assert cache.get(tasks.LOCK_KEY) is None


def test_solo_los_creados_quedan_nuevo(google):
    existente = Lead.objects.create(
        nombre="Viejo nombre", place_id="ChIJFicticio_Ferreteria01", status="reunion", score=70
    )
    tasks.prospect_weekly()
    existente.refresh_from_db()
    assert (existente.status, existente.score, existente.nombre) == ("reunion", 70, "Ferretería El Tornillo")
    assert Lead.objects.exclude(pk=existente.pk).filter(status="nuevo").count() == 3


def test_resumen_se_manda_a_ulises(google, setup):
    tasks.prospect_weekly()
    assert len(setup.sent) == 1
    text = setup.sent[0].text
    assert "Leads nuevos: 4" in text and "Búsquedas: 2/2" in text and "898" in text


def test_tarea_registrada_con_su_nombre(google):
    from core.celery import app

    assert tasks.prospect_weekly.name == "apps.leads.tasks.prospect_weekly"
    assert "apps.leads.tasks.prospect_weekly" in app.tasks  # /buscar ahora usa send_task por nombre
    assert tasks.prospect_weekly.delay().get()["leads_nuevos"] == 4


# --- Refresco -------------------------------------------------------------------


def test_refresca_lead_de_31_dias_sin_pisar_estado(google):
    viejo = _stale_lead(status=LeadStatus.CONTACTADO, web="https://viejo.example/")
    fresco = _stale_lead(place_id="ChIJFicticio_Fresco", days=29)
    detalle = {
        "id": OLD_ID,
        "displayName": {"text": "Gimnasio Nuevo Nombre"},
        "nationalPhoneNumber": "03472 11-2222",
        "websiteUri": "https://gym-nuevo.example/",
        "rating": 4.5,
        "userRatingCount": 40,
        "types": ["gym"],
    }
    route = google.get(_details_url(OLD_ID)).mock(return_value=httpx.Response(200, json=detalle))
    web = google.get("https://gym-nuevo.example/").mock(return_value=httpx.Response(200, html=PAGE))

    summary = tasks.prospect_weekly()

    assert summary["refrescados"] == 1 and route.call_count == 1
    viejo.refresh_from_db()
    assert viejo.status == "contactado"
    assert (viejo.nombre, viejo.telefono, viejo.user_rating_count) == ("Gimnasio Nuevo Nombre", "03472 11-2222", 40)
    assert (viejo.rubro, viejo.localidad) == ("gimnasio", "Saira, Córdoba")
    assert viejo.refreshed_at == dj_tz.now()
    # La web cambió en el refresco: se vuelve a chequear.
    assert web.call_count == 1 and viejo.web_check["url"] == "https://gym-nuevo.example/"
    fresco.refresh_from_db()
    assert fresco.refreshed_at < dj_tz.now() - timedelta(days=28)  # 29 días: no se toca
    assert summary["places_restantes"] == 900 - 3


def test_refresco_404_descarta_y_borra_datos_de_google(google):
    nuevo = _stale_lead(place_id="ChIJFicticio_Cerrado")
    cliente = _stale_lead(place_id="ChIJFicticio_CerradoCliente", status=LeadStatus.CLIENTE, telefono="03472 1")
    for pid in ("ChIJFicticio_Cerrado", "ChIJFicticio_CerradoCliente"):
        google.get(_details_url(pid)).mock(return_value=httpx.Response(404, json={"error": {"status": "NOT_FOUND"}}))

    summary = tasks.prospect_weekly()

    assert summary["no_encontrados"] == 2 and summary["refrescados"] == 0
    nuevo.refresh_from_db()
    cliente.refresh_from_db()
    assert (nuevo.status, nuevo.place_id, nuevo.rating, nuevo.user_rating_count, nuevo.types) == (
        "descartado", None, None, None, []
    )
    assert cliente.status == "cliente" and cliente.place_id is None and cliente.telefono == "03472 1"
    interaction = Interaction.objects.get(lead=nuevo)
    assert interaction.kind == InteractionKind.ESTADO.value
    assert interaction.extra == {"place_id": "ChIJFicticio_Cerrado", "status_anterior": "nuevo"}
    assert Interaction.objects.filter(lead=cliente).count() == 1

    # La semana siguiente no se vuelve a consultar (ya no tiene place_id).
    with freeze_time(NOW + timedelta(days=7)):
        again = tasks.prospect_weekly()
    assert again["no_encontrados"] == 0


def test_refresco_respeta_margen_de_cupo(google, settings):
    settings.PLACES_MONTHLY_REQUEST_LIMIT = 2 + tasks.REFRESH_MIN_REMAINING + 1
    _stale_lead(place_id="ChIJFicticio_A")
    _stale_lead(place_id="ChIJFicticio_B")
    for pid in ("ChIJFicticio_A", "ChIJFicticio_B"):
        google.get(_details_url(pid)).mock(return_value=httpx.Response(200, json={"id": pid, "displayName": {"text": pid}}))

    summary = tasks.prospect_weekly()

    assert (summary["refrescados"], summary["refresco_pendiente"]) == (1, 1)
    assert summary["places_restantes"] == tasks.REFRESH_MIN_REMAINING
    assert summary["cortado"] is None


# --- Cortes ---------------------------------------------------------------------


def test_cupo_agotado_a_mitad_corta_limpio(google, settings, setup):
    settings.PLACES_MONTHLY_REQUEST_LIMIT = 1
    _stale_lead()
    route = google.get(_details_url(OLD_ID)).mock(return_value=httpx.Response(200, json={"id": OLD_ID}))

    summary = tasks.prospect_weekly()

    assert summary["cortado"] == "cupo"
    assert (summary["busquedas"], summary["busquedas_total"]) == (1, 2)
    assert google.search.call_count == 1 and not route.called
    assert summary["leads_nuevos"] == 3
    assert summary["chequeados"] == 3  # el chequeo de web no gasta Places: corre igual
    assert summary["refresco_pendiente"] == 1
    assert summary["places_restantes"] == 0
    assert "Se cortó por cupo" in setup.sent[-1].text
    assert cache.get(tasks.LOCK_KEY) is None


def test_presupuesto_agotado_corta_limpio(google):
    from core import costs

    costs.track("anthropic:sonnet", "gasto previo", 9)
    summary = tasks.prospect_weekly()
    assert summary["cortado"] == "cupo" and summary["busquedas"] == 0
    assert not google.search.called


def test_sin_clave_sale_sin_error(google, settings, setup):
    settings.GOOGLE_PLACES_KEY = ""
    summary = tasks.prospect_weekly()
    assert summary["cortado"] == "no_configurado"
    assert not google.search.called and Lead.objects.count() == 0
    assert "GOOGLE_PLACES_KEY" in setup.sent[-1].text


def test_error_en_una_busqueda_sigue_con_las_demas(settings):
    def flaky(request):
        if json.loads(request.content)["textQuery"].startswith("ferretería"):
            return httpx.Response(500, text="boom")
        return _search(request)

    with respx.mock(assert_all_mocked=True) as mock:
        mock.post(places.SEARCH_URL).mock(side_effect=flaky)
        mock.get("https://ropa-leones.example/").mock(return_value=httpx.Response(200, html=PAGE))
        summary = tasks.prospect_weekly()
    assert summary["busquedas"] == 1 and summary["leads_nuevos"] == 1
    assert len(summary["errores"]) == 1 and "500" in summary["errores"][0]


# --- Lock -----------------------------------------------------------------------


def test_lock_no_deja_correr_dos_a_la_vez(google, setup):
    cache.add(tasks.LOCK_KEY, "otra-corrida", timeout=60)
    assert tasks.prospect_weekly() == {"skipped": "lock"}
    assert not google.search.called and setup.sent == []
    assert cache.get(tasks.LOCK_KEY) == "otra-corrida"  # no borra el lock ajeno


def test_lock_se_libera_si_la_corrida_falla(monkeypatch):
    def boom(**kwargs):
        raise RuntimeError("explotó")

    monkeypatch.setattr(tasks, "run_prospection", boom)
    # Ya no sube la excepción: la tarea manda el resumen con el error (R4) y libera el lock.
    assert tasks.prospect_weekly()["fatal"] == "RuntimeError"
    assert cache.get(tasks.LOCK_KEY) is None


# --- needs_webcheck -------------------------------------------------------------


@pytest.mark.parametrize(
    ("web", "check", "expected"),
    [
        ("", {}, True),
        ("", {"exists": False, "checked_at": "2026-09-20T00:00:00+00:00"}, False),
        ("", {"exists": False, "checked_at": "2026-08-01T00:00:00+00:00"}, True),  # > 30 días
        ("a.example", {"exists": False, "checked_at": "2026-09-20T00:00:00+00:00"}, True),  # apareció web
        ("a.example", {"exists": True, "url": "a.example", "instagram": [], "checked_at": "2026-09-20T00:00:00+00:00"}, False),
        # leads-ig: chequeado antes de que se guardara el Instagram enlazado: se repite (es gratis).
        ("a.example", {"exists": True, "url": "a.example", "checked_at": "2026-09-20T00:00:00+00:00"}, True),
        ("b.example", {"exists": True, "url": "a.example", "checked_at": "2026-09-20T00:00:00+00:00"}, True),
        ("a.example", {"exists": True, "url": "a.example", "checked_at": "basura"}, True),
    ],
)
def test_needs_webcheck(web, check, expected):
    assert tasks.needs_webcheck(Lead(nombre="x", web=web, web_check=check), NOW) is expected
