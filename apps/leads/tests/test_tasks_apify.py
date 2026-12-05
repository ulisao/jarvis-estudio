"""Tests de 10.D1 (`prospect_weekly` con `LEADS_SOURCE`): Apify y webs mockeados."""

from datetime import timedelta

import httpx
import pytest
import respx
from django.core.cache import cache
from django.utils import timezone as dj_tz

from core import costs
from core.contracts import registry
from core.contracts.fakes import FakeNotifier

from apps.leads import maps_apify, tasks
from apps.leads.models import Lead, SearchTarget

DS = "ds1"
PAGE = "<html><head><meta name='viewport' content='width=device-width'></head><body>hola</body></html>"


def _item(place_id="ChIJFicticio_A1"):
    return {
        "title": "Ferretería El Tornillo",
        "categoryName": "Ferretería",
        "address": "Belgrano 10, X2580 Marcos Juárez, Córdoba, Argentina",
        "website": "http://ferreteriaeltornillo.example/",
        "totalScore": 4.6,
        "reviewsCount": 31,
        "placeId": place_id,
        "searchString": "ferretería en Marcos Juárez, Córdoba",
    }


def _run(status):
    return httpx.Response(200, json={"data": {"id": "r1", "status": status, "defaultDatasetId": DS}})


@pytest.fixture(autouse=True)
def setup(db, settings):
    settings.LEADS_SOURCE = "apify"
    settings.APIFY_TOKEN = "token-ficticio"
    SearchTarget.objects.update(activo=False)
    SearchTarget.objects.filter(rubro="ferretería", localidad="Marcos Juárez, Córdoba").update(activo=True)
    cache.clear()
    with registry.override("notifier", FakeNotifier()) as notifier:
        yield notifier
    cache.clear()


@pytest.fixture
def apify():
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as mock:
        mock.start = mock.post(maps_apify.RUNS_URL).mock(return_value=_run("READY"))
        mock.status = mock.get(maps_apify.RUN_URL.format(run_id="r1")).mock(return_value=_run("SUCCEEDED"))
        mock.items = mock.get(maps_apify.ITEMS_URL.format(dataset_id=DS)).mock(
            return_value=httpx.Response(200, json=[_item()])
        )
        mock.web = mock.get("http://ferreteriaeltornillo.example/").mock(return_value=httpx.Response(200, html=PAGE))
        yield mock


def _client():
    return maps_apify.ApifyMapsClient(poll_interval=0, sleep=lambda s: None)


def test_prospeccion_con_apify_crea_leads_y_chequea_web(apify):
    summary = tasks.run_prospection(apify_client=_client())
    assert summary["fuente"] == "apify"
    assert summary["leads_nuevos"] == 1
    assert summary["busquedas"] == 1
    assert summary["chequeados"] == 1
    assert apify.start.call_count == 1
    assert summary["tocados"] == [Lead.objects.get().pk]  # para el Instagram automático


def test_con_apify_no_refresca_leads_viejos(apify):
    old = Lead.objects.create(
        nombre="Viejo",
        place_id="ChIJFicticio_Viejo",
        status="nuevo",
        refreshed_at=dj_tz.now() - timedelta(days=60),
    )
    summary = tasks.run_prospection(apify_client=_client())
    assert summary["refrescados"] == 0
    assert summary["refresco_pendiente"] == 0
    old.refresh_from_db()
    assert old.place_id == "ChIJFicticio_Viejo"  # ni 404 ni refresco


def test_sin_token_resume_no_configurado(apify, settings):
    settings.APIFY_TOKEN = ""
    summary = tasks.run_prospection()
    assert summary["cortado"] == "no_configurado"
    assert "falta APIFY_TOKEN en .env" in tasks.format_summary(summary)
    assert apify.start.call_count == 0


def test_presupuesto_negado_resume_cupo(apify, monkeypatch):
    monkeypatch.setattr(costs, "allow", lambda *a, **k: False)
    summary = tasks.run_prospection(apify_client=_client())
    assert summary["cortado"] == "cupo"
    text = tasks.format_summary(summary)
    assert "presupuesto" in text.lower()
    assert "Places" not in text
    assert apify.start.call_count == 0


def test_run_fallido_queda_en_errores(apify):
    apify.status.mock(return_value=_run("FAILED"))
    summary = tasks.run_prospection(apify_client=_client())
    assert len(summary["errores"]) == 1
    assert summary["busquedas"] == 0


def test_un_error_inesperado_queda_en_errores_y_sigue_el_resumen(apify, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("se rompió algo")

    monkeypatch.setattr(maps_apify, "run_targets", boom)
    summary = tasks.run_prospection(apify_client=_client())
    assert summary["errores"] == ["apify: RuntimeError"]
    assert "Errores: 1" in tasks.format_summary(summary)


def test_cuenta_las_filas_salteadas_en_el_resumen(apify, monkeypatch):
    apify.items.mock(return_value=httpx.Response(200, json=[_item("ChIJRota_X1"), _item("ChIJBuena_B2")]))
    real = tasks.DjangoLeadRepository.upsert_from_place

    def upsert(self, place):
        if place.place_id == "ChIJRota_X1":
            raise ValueError("fila rota")
        return real(self, place)

    monkeypatch.setattr(tasks.DjangoLeadRepository, "upsert_from_place", upsert)
    summary = tasks.run_prospection(apify_client=_client())
    assert summary["leads_nuevos"] == 1 and summary["salteados"] == 1
    assert "Salteados (datos rotos): 1" in tasks.format_summary(summary)


def test_la_tarea_avisa_aunque_la_corrida_reviente(setup, monkeypatch):
    def boom(**k):
        raise RuntimeError("se cayó la base")

    monkeypatch.setattr(tasks, "run_prospection", boom)
    summary = tasks.prospect_weekly()
    assert summary["fatal"] == "RuntimeError"
    assert "se cortó por un error (RuntimeError)" in setup.last.text
    assert cache.get(tasks.LOCK_KEY) is None  # el lock se libera igual


def test_con_places_un_error_inesperado_en_una_busqueda_no_corta_las_demas(settings, monkeypatch):
    from apps.leads import places

    settings.LEADS_SOURCE = "places"
    SearchTarget.objects.filter(rubro="ropa").update(activo=True)
    llamadas = []

    def run_search(target, **k):
        llamadas.append(target.rubro)
        if len(llamadas) == 1:
            raise RuntimeError("raro")
        return []

    monkeypatch.setattr(places, "run_search", run_search)
    monkeypatch.setattr(places, "remaining_requests", lambda: 900)
    summary = tasks.run_prospection(client=object())
    assert len(llamadas) == SearchTarget.objects.filter(activo=True).count() >= 2
    assert summary["errores"][0].endswith("RuntimeError")


def test_resumen_apify_no_habla_de_requests_de_places(apify):
    text = tasks.format_summary(tasks.run_prospection(apify_client=_client()))
    assert "Requests de Places" not in text
    assert "Leads nuevos: 1" in text
    assert "Búsquedas: 1/1" in text


def test_fuente_places_sigue_usando_places(settings):
    settings.LEADS_SOURCE = "places"
    settings.GOOGLE_PLACES_KEY = ""
    summary = tasks.run_prospection()
    assert summary["fuente"] == "places"
    assert summary["cortado"] == "no_configurado"
    assert "GOOGLE_PLACES_KEY" in tasks.format_summary(summary)
