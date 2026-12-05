"""Tests de 10.D1 (`maps_apify`): Apify mockeado con respx, sin red real."""

import json

import httpx
import pytest
import respx

from core import costs
from core.contracts.ports import BudgetExceeded

from apps.leads import maps_apify
from apps.leads.models import Lead, SearchTarget
from apps.leads.repository import DjangoLeadRepository

RUN_ID = "run123"
DATASET_ID = "ds456"
RUNS_URL = maps_apify.RUNS_URL
RUN_URL = maps_apify.RUN_URL.format(run_id=RUN_ID)
ITEMS_URL = maps_apify.ITEMS_URL.format(dataset_id=DATASET_ID)


def _item(place_id="ChIJFicticio_A1", search="ferretería en Marcos Juárez, Córdoba", **extra):
    base = {
        "title": "Ferretería El Tornillo",
        "categoryName": "Ferretería",
        "address": "Belgrano 10, Marcos Juárez, Córdoba",
        "phone": "03472 49-0001",
        "website": "http://ferreteriaeltornillo.example/",
        "totalScore": 4.6,
        "reviewsCount": 31,
        "placeId": place_id,
        "location": {"lat": -32.7, "lng": -62.1},
        "url": "https://www.google.com/maps/place/?q=place_id:" + place_id,
        "searchString": search,
    }
    base.update(extra)
    return base


def _run(status="SUCCEEDED"):
    return httpx.Response(200, json={"data": {"id": RUN_ID, "status": status, "defaultDatasetId": DATASET_ID}})


@pytest.fixture(autouse=True)
def setup(db, settings):
    from django.core.cache import cache

    settings.APIFY_TOKEN = "token-ficticio"
    SearchTarget.objects.update(activo=False)
    cache.clear()  # la corrida en curso se guarda en la cache (R5)
    yield
    cache.clear()


@pytest.fixture
def targets():
    return [
        SearchTarget.objects.get_or_create(rubro="ferretería", localidad="Marcos Juárez, Córdoba")[0],
        SearchTarget.objects.get_or_create(rubro="ropa", localidad="Leones, Córdoba")[0],
    ]


@pytest.fixture
def apify():
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as mock:
        mock.start = mock.post(RUNS_URL).mock(return_value=_run("READY"))
        mock.status = mock.get(RUN_URL).mock(return_value=_run("SUCCEEDED"))
        mock.items = mock.get(ITEMS_URL).mock(return_value=httpx.Response(200, json=[_item()]))
        mock.abort = mock.post(maps_apify.ABORT_URL.format(run_id=RUN_ID)).mock(return_value=_run("ABORTED"))
        yield mock


def _client(**kw):
    kw.setdefault("poll_interval", 0)
    kw.setdefault("sleep", lambda s: None)
    return maps_apify.ApifyMapsClient(**kw)


def test_mapea_item_a_place_data(apify, targets):
    places = _client().search(targets)
    assert len(places) == 1
    p = places[0]
    assert p.place_id == "ChIJFicticio_A1"
    assert p.nombre == "Ferretería El Tornillo"
    assert p.direccion.startswith("Belgrano 10")
    assert p.telefono == "03472 49-0001"
    assert p.web == "http://ferreteriaeltornillo.example/"
    assert p.rating == 4.6
    assert p.user_rating_count == 31
    assert p.types == ["Ferretería"]
    # rubro y localidad salen del searchString
    assert (p.rubro, p.localidad) == ("ferretería", "Marcos Juárez, Córdoba")


def test_un_solo_arranque_con_todas_las_busquedas_y_tope(apify, targets):
    _client(max_per_search=5).search(targets)
    assert apify.start.call_count == 1
    request = apify.start.calls[0].request
    body = json.loads(request.content)
    assert body["searchStringsArray"] == ["ferretería en Marcos Juárez, Córdoba", "ropa en Leones, Córdoba"]
    assert body["maxCrawledPlacesPerSearch"] == 5
    # sin add-ons
    assert not body.get("scrapeContacts")
    assert not body.get("maxReviews")
    assert not body.get("maxImages")
    assert request.headers["authorization"] == "Bearer token-ficticio"


def test_tope_configurable_por_settings(apify, targets, settings):
    settings.APIFY_MAPS_MAX_PER_SEARCH = 3
    _client().search(targets)
    assert json.loads(apify.start.calls[0].request.content)["maxCrawledPlacesPerSearch"] == 3


def test_sin_token_no_hace_requests(apify, targets, settings):
    settings.APIFY_TOKEN = ""
    with pytest.raises(maps_apify.ApifyMapsNotConfigured):
        _client().search(targets)
    assert apify.start.call_count == 0


def test_presupuesto_negado_no_arranca(apify, targets, monkeypatch):
    seen = {}

    def deny(proveedor, estimado=0):
        seen["args"] = (proveedor, float(estimado))
        return False

    monkeypatch.setattr(costs, "allow", deny)
    with pytest.raises(maps_apify.ApifyMapsBudgetExceeded) as exc:
        _client().search(targets)
    assert isinstance(exc.value, BudgetExceeded)
    assert seen["args"][0] == "apify"
    assert seen["args"][1] == pytest.approx(0.007 + 2 * 5 * 0.005)
    assert apify.start.call_count == 0


def test_registra_costo_real(apify, targets):
    from core.costs.models import ApiCost

    apify.items.mock(return_value=httpx.Response(200, json=[_item(), _item("ChIJFicticio_B2")]))
    _client().search(targets)
    row = ApiCost.objects.get(proveedor="apify")
    assert float(row.usd) == pytest.approx(0.007 + 2 * 0.005)


def test_polling_espera_hasta_succeeded(apify, targets):
    apify.status.mock(side_effect=[_run("RUNNING"), _run("RUNNING"), _run("SUCCEEDED")])
    assert len(_client().search(targets)) == 1
    assert apify.status.call_count == 3


def test_run_fallido_levanta_error(apify, targets):
    apify.status.mock(return_value=_run("FAILED"))
    with pytest.raises(maps_apify.ApifyMapsError):
        _client().search(targets)
    assert apify.items.call_count == 0


def test_timeout_de_polling_aborta_y_levanta(apify, targets):
    apify.status.mock(return_value=_run("RUNNING"))
    with pytest.raises(maps_apify.ApifyMapsError, match="tiempo"):
        _client(timeout_s=3, poll_interval=1).search(targets)
    assert apify.abort.call_count == 1
    assert apify.items.call_count == 0


@pytest.mark.parametrize(
    "rompe",
    [
        lambda m: m.status.mock(return_value=httpx.Response(200, json={"data": {"id": RUN_ID, "status": "SUCCEEDED"}})),
        lambda m: m.items.mock(return_value=httpx.Response(500, text="boom")),
        lambda m: m.items.mock(return_value=httpx.Response(200, json={"no": "lista"})),
    ],
    ids=["sin_dataset", "items_500", "items_no_lista"],
)
def test_corrida_arrancada_que_falla_despues_registra_el_estimado(apify, targets, rompe):
    from core.costs.models import ApiCost

    rompe(apify)
    with pytest.raises(maps_apify.ApifyMapsError):
        _client().search(targets)
    row = ApiCost.objects.get(proveedor="apify")
    assert float(row.usd) == pytest.approx(maps_apify.estimate_usd(2, 5))
    assert row.metadata["status"] == "failed"


def test_un_item_roto_no_tira_la_corrida(apify, targets, monkeypatch):
    real = maps_apify._parse_item

    def parse(raw, by_search):
        if raw.get("placeId") == "ChIJRoto_X9":
            raise OverflowError("dato imposible")
        return real(raw, by_search)

    monkeypatch.setattr(maps_apify, "_parse_item", parse)
    apify.items.mock(return_value=httpx.Response(200, json=[_item("ChIJRoto_X9"), _item("ChIJBueno_B2")]))
    places = _client().search(targets)
    assert [p.place_id for p in places] == ["ChIJBueno_B2"]


def test_run_targets_sigue_si_un_lead_no_se_puede_guardar(apify, targets):
    apify.items.mock(return_value=httpx.Response(200, json=[_item("ChIJFalla_A1"), _item("ChIJBueno_B2")]))

    class Repo(DjangoLeadRepository):
        def upsert_from_place(self, place):
            if place.place_id == "ChIJFalla_A1":
                raise ValueError("fila rota")
            return super().upsert_from_place(place)

    leads = maps_apify.run_targets(targets, client=_client(), repo=Repo())
    assert [lead.place_id for lead in leads] == ["ChIJBueno_B2"]
    assert Lead.objects.filter(place_id="ChIJBueno_B2").exists()


# --- R5: polling con reintentos, abortar al rendirse y reusar la corrida ------------------------


def test_polling_reintenta_errores_de_red_con_espera_creciente(apify, targets):
    sleeps = []
    apify.status.mock(side_effect=[
        httpx.ConnectError("sin red"), httpx.Response(502, text="bad gateway"), _run("RUNNING"), _run("SUCCEEDED"),
    ])
    places = _client(poll_interval=1, sleep=sleeps.append).search(targets)
    assert len(places) == 1
    assert sleeps == [2, 4, 1]  # backoff tras cada falla; vuelve al intervalo normal al responder
    assert apify.abort.call_count == 0


def test_polling_que_no_se_recupera_aborta_la_corrida(apify, targets):
    from django.core.cache import cache

    from core.costs.models import ApiCost

    apify.status.mock(return_value=httpx.Response(503, text="caído"))
    with pytest.raises(maps_apify.ApifyMapsError, match="consultar"):
        _client().search(targets)
    assert apify.abort.call_count == 1  # no queda corriendo (y cobrando) sola
    assert cache.get(maps_apify.RUN_CACHE_KEY) is None
    assert ApiCost.objects.get(proveedor="apify").metadata["status"] == "failed"


def test_si_falla_al_bajar_los_items_la_proxima_reusa_la_corrida(apify, targets):
    from core.costs.models import ApiCost

    apify.items.mock(side_effect=[httpx.Response(500, text="boom"), httpx.Response(200, json=[_item()])])
    with pytest.raises(maps_apify.ApifyMapsError):
        _client().search(targets)
    places = _client().search(targets)  # p. ej. /buscar ahora después del aviso de error
    assert [p.place_id for p in places] == ["ChIJFicticio_A1"]
    assert apify.start.call_count == 1  # no se pagó otra corrida
    assert ApiCost.objects.filter(proveedor="apify").count() == 1


def test_una_corrida_fallida_en_apify_no_se_reusa(apify, targets):
    apify.status.mock(side_effect=[_run("FAILED"), _run("SUCCEEDED")])
    with pytest.raises(maps_apify.ApifyMapsError):
        _client().search(targets)
    _client().search(targets)
    assert apify.start.call_count == 2


def test_otras_busquedas_no_reusan_la_corrida(apify, targets):
    apify.items.mock(side_effect=[httpx.Response(500, text="boom"), httpx.Response(200, json=[_item()])])
    with pytest.raises(maps_apify.ApifyMapsError):
        _client().search(targets)
    _client().search(targets[:1])
    assert apify.start.call_count == 2


def test_error_http_al_arrancar(apify, targets):
    apify.start.mock(return_value=httpx.Response(500, text="boom"))
    with pytest.raises(maps_apify.ApifyMapsError):
        _client().search(targets)


def test_descarta_items_sin_place_id_o_cerrados_y_dedupe(apify, targets):
    apify.items.mock(
        return_value=httpx.Response(
            200,
            json=[
                _item(),
                _item(),  # duplicado
                _item(placeId=""),
                _item("ChIJFicticio_C3", permanentlyClosed=True),
                {"error": "x"},
            ],
        )
    )
    places = _client().search(targets)
    assert [p.place_id for p in places] == ["ChIJFicticio_A1"]


def test_run_targets_hace_upsert_y_deduplica_contra_leads_existentes(apify, targets):
    Lead.objects.create(nombre="Viejo nombre", place_id="ChIJFicticio_A1", status="contactado")
    leads = maps_apify.run_targets(targets, client=_client(), repo=DjangoLeadRepository())
    assert len(leads) == 1
    assert Lead.objects.filter(place_id="ChIJFicticio_A1").count() == 1
    lead = Lead.objects.get(place_id="ChIJFicticio_A1")
    assert lead.nombre == "Ferretería El Tornillo"
    assert lead.status == "contactado"  # no pisa estado
    targets[0].refresh_from_db()
    targets[1].refresh_from_db()
    assert targets[0].last_results == 1
    assert targets[1].last_results == 0


def test_leads_nuevos_quedan_con_origen_places(apify, targets):
    maps_apify.run_targets(targets, client=_client(), repo=DjangoLeadRepository())
    assert Lead.objects.get(place_id="ChIJFicticio_A1").source == "places"


# --- 10.D2: filtro de zona ------------------------------------------------------


def _search_con(apify, items, targets):
    apify.items.mock(return_value=httpx.Response(200, json=items))
    client = _client()
    return client, client.search(targets)


def test_descarta_fuera_de_zona_y_cuenta(apify, targets):
    items = [
        _item("P1"),
        _item("P2", address="Paso Córdoba, General Roca, Río Negro, Argentina", title="Fuera"),
        _item("P3", address="", title="Sin ubicación"),
        _item("P4", title="Marcos Juárez", categoryName=None),  # listado que es el pueblo
        _item("P5", address="x", city="Marcos Juárez", state="Córdoba", title="Estructurado"),
    ]
    client, places = _search_con(apify, items, targets)
    assert sorted(p.place_id for p in places) == ["P1", "P5"]
    assert client.last_descartados == 3
