"""Rotación de búsquedas (leads-ig): ~70 lugares por semana, las que hace más que no corren primero."""

import json
from datetime import timedelta

import httpx
import pytest
import respx
from django.core.cache import cache
from django.utils import timezone
from freezegun import freeze_time

from core.contracts import registry
from core.contracts.fakes import FakeNotifier

from apps.leads import maps_apify, tasks
from apps.leads.models import SearchTarget

DS = "ds1"


@pytest.fixture(autouse=True)
def setup(db, settings):
    settings.LEADS_SOURCE = "apify"
    settings.APIFY_TOKEN = "token-ficticio"
    settings.APIFY_MAPS_MAX_PER_SEARCH = 5
    settings.PROSPECCION_LUGARES_SEMANALES = 70
    cache.clear()
    with registry.override("notifier", FakeNotifier()) as notifier:
        yield notifier
    cache.clear()


def _run(status):
    return httpx.Response(200, json={"data": {"id": "r1", "status": status, "defaultDatasetId": DS}})


@pytest.fixture
def apify():
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as mock:
        mock.start = mock.post(maps_apify.RUNS_URL).mock(return_value=_run("READY"))
        mock.get(maps_apify.RUN_URL.format(run_id="r1")).mock(return_value=_run("SUCCEEDED"))
        mock.get(maps_apify.ITEMS_URL.format(dataset_id=DS)).mock(return_value=httpx.Response(200, json=[]))
        yield mock


def _solo(*rubros, localidad="Saira, Córdoba"):
    SearchTarget.objects.update(activo=False)
    return [SearchTarget.objects.create(rubro=r, localidad=localidad, activo=True) for r in rubros]


@pytest.mark.parametrize(
    "activas, por_busqueda, lugares, esperado",
    [(66, 5, 70, 14), (66, 5, 72, 14), (3, 5, 70, 3), (66, 5, 3, 1), (66, 7, 70, 10), (66, 5, 0, 0), (0, 5, 70, 0)],
)
def test_cantidad_de_busquedas(activas, por_busqueda, lugares, esperado):
    assert tasks.cantidad_de_busquedas(activas, por_busqueda, lugares) == esperado


def test_con_la_config_por_defecto_toca_14_busquedas():
    activas = SearchTarget.objects.filter(activo=True).count()
    elegidas, total = tasks.busquedas_de_la_semana(5)
    assert total == activas >= 14
    assert len(elegidas) == 14


def test_primero_las_que_nunca_corrieron_y_despues_las_mas_viejas():
    a, b, c, d = _solo("uno", "dos", "tres", "cuatro")
    ahora = timezone.now()
    SearchTarget.objects.filter(pk=a.pk).update(last_run_at=ahora - timedelta(days=7))
    SearchTarget.objects.filter(pk=b.pk).update(last_run_at=ahora - timedelta(days=21))
    elegidas, total = tasks.busquedas_de_la_semana(5, lugares=15)
    assert [t.pk for t in elegidas] == [c.pk, d.pk, b.pk]
    assert total == 4


def test_lugares_sale_de_la_config(settings):
    _solo("uno", "dos", "tres")
    settings.PROSPECCION_LUGARES_SEMANALES = 10
    elegidas, _ = tasks.busquedas_de_la_semana(5)
    assert len(elegidas) == 2


def test_la_corrida_manda_solo_las_de_la_semana_y_la_siguiente_rota(apify, settings):
    settings.PROSPECCION_LUGARES_SEMANALES = 10  # 2 búsquedas por semana
    _solo("rubro0", "rubro1", "rubro2")
    client = maps_apify.ApifyMapsClient(poll_interval=0, sleep=lambda s: None)
    with freeze_time("2026-11-01 05:00:00"):
        primera = tasks.run_prospection(apify_client=client)
    body = json.loads(apify.start.calls.last.request.content)
    assert body["searchStringsArray"] == ["rubro0 en Saira, Córdoba", "rubro1 en Saira, Córdoba"]
    assert (primera["busquedas"], primera["busquedas_total"], primera["busquedas_activas"]) == (2, 2, 3)
    with freeze_time("2026-11-08 05:00:00"):
        tasks.run_prospection(apify_client=client)
    body = json.loads(apify.start.calls.last.request.content)
    assert body["searchStringsArray"] == ["rubro2 en Saira, Córdoba", "rubro0 en Saira, Córdoba"]


def test_una_corrida_que_falla_deja_las_mismas_para_la_proxima(apify, settings):
    settings.PROSPECCION_LUGARES_SEMANALES = 5
    _solo("rubro0", "rubro1")
    apify.get(maps_apify.RUN_URL.format(run_id="r1")).mock(return_value=_run("FAILED"))
    client = maps_apify.ApifyMapsClient(poll_interval=0, sleep=lambda s: None)
    tasks.run_prospection(apify_client=client)
    assert not SearchTarget.objects.filter(activo=True, last_run_at__isnull=False).exists()
    elegidas, _ = tasks.busquedas_de_la_semana(5)
    assert [t.rubro for t in elegidas] == ["rubro0"]


def test_el_presupuesto_de_la_corrida_baja_a_70_lugares(apify, monkeypatch):
    vistos = []
    monkeypatch.setattr(maps_apify.costs, "allow", lambda proveedor, est: vistos.append(est) or True)
    client = maps_apify.ApifyMapsClient(poll_interval=0, sleep=lambda s: None)
    tasks.run_prospection(apify_client=client)
    assert vistos == [pytest.approx(0.357)]  # 0,007 + 14 × 5 × 0,005
    assert len(json.loads(apify.start.calls.last.request.content)["searchStringsArray"]) == 14


def test_resumen_dice_entre_cuantas_activas_rotan():
    base = {**tasks._empty_summary(), "fuente": "apify"}
    text = tasks.format_summary({**base, "busquedas": 14, "busquedas_total": 14, "busquedas_activas": 66})
    assert "Búsquedas: 14/14 (rotan entre 66 activas)" in text
    text = tasks.format_summary({**base, "busquedas": 2, "busquedas_total": 2, "busquedas_activas": 2})
    assert "Búsquedas: 2/2\n" in text and "rotan" not in text
