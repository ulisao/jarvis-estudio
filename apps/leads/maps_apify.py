"""Fuente de leads: Google Maps Scraper de Apify (10.D1).

Alternativa a `places.py` (Google Cloud con billing bloqueado por anti-fraude): sale de
Google Maps igual, pero vía el actor `compass/crawler-google-places`. `places.py` queda
como camino alternativo (`LEADS_SOURCE = "places"`).

Uso (lo que llama `tasks.run_prospection` con `LEADS_SOURCE = "apify"`):

    leads = maps_apify.run_targets(SearchTarget.objects.filter(activo=True))

Contrato del actor (verificado en la página y el input-schema de Apify):
- Input: `searchStringsArray` (lista de textos; cada uno `"<rubro> en <localidad>"`, la
  localidad lleva provincia), `maxCrawledPlacesPerSearch` (tope por búsqueda),
  `language`. `locationQuery` es UN solo string para todas las búsquedas, por eso no se
  usa: la localidad va dentro de cada search string. Sin add-ons: no se mandan
  `scrapePlaceDetailPage`, `maxReviews`, `maxImages`, `scrapeContacts`,
  `scrapeSocialMediaProfiles` ni `maximumLeadsEnrichmentRecords` (todos default apagados).
- Output (dataset items): `title`, `categoryName`, `address`, `city`, `state`,
  `postalCode`, `neighborhood`, `phone`, `website`,
  `totalScore`, `reviewsCount`, `placeId`, `location{lat,lng}`, `url`, `searchString`,
  `permanentlyClosed`, `temporarilyClosed`. `PlaceData` no tiene coordenadas ni URL de
  Maps (contrato de `core/`, no se toca): se descartan.

Flujo asíncrono (el endpoint síncrono corta a ~300 s y 48 búsquedas pueden pasarse):
1. `POST /v2/acts/compass~crawler-google-places/runs` — UN solo arranque para todas.
2. Polling de `GET /v2/actor-runs/{id}` cada `poll_interval` s hasta `SUCCEEDED`; si pasa
   `timeout_s` (default 20 min) se aborta la corrida y se levanta `ApifyMapsError`.
   `FAILED`/`ABORTED`/`TIMED-OUT` también levantan `ApifyMapsError`. Un error al consultar
   (red, 5xx) se reintenta con espera creciente; después de `POLL_RETRIES` seguidos se aborta.
   El `run_id` queda en la cache hasta usar su dataset: si falla algo de nuestro lado, la
   próxima búsqueda con los mismos parámetros (24 h) la reusa en vez de pagar otra.
3. `GET /v2/datasets/{defaultDatasetId}/items`.

Presupuesto: `costs.allow("apify", 0.007 + búsquedas * tope * 0.005)` antes (precio
conservador del plan gratis: ~USD 5 por 1000 lugares + USD 0.007 por arranque); después
`costs.track("apify", ...)` con `0.007 + lugares devueltos * 0.005`. Si la corrida falla
o se aborta se registra la estimación completa (el costo real no se conoce).

El token va solo en el header `Authorization`; nunca en mensajes ni logs.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from typing import Any, Callable, Iterable

import httpx
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from core import costs
from core.contracts import types as ct
from core.contracts.ports import BudgetExceeded

from . import zona

logger = logging.getLogger(__name__)

__all__ = [
    "ApifyMapsClient",
    "ApifyMapsError",
    "ApifyMapsNotConfigured",
    "ApifyMapsBudgetExceeded",
    "run_targets",
    "estimate_usd",
]

PROVIDER = "apify"
ACTOR = "compass~crawler-google-places"
API = "https://api.apify.com/v2"
RUNS_URL = f"{API}/acts/{ACTOR}/runs"
RUN_URL = API + "/actor-runs/{run_id}"
ABORT_URL = API + "/actor-runs/{run_id}/abort"
ITEMS_URL = API + "/datasets/{dataset_id}/items"

START_FEE_USD = 0.007
PLACE_USD = 0.005
DEFAULT_MAX_PER_SEARCH = 5
DEFAULT_POLL_INTERVAL_S = 10.0
DEFAULT_TIMEOUT_S = 20 * 60.0
HTTP_TIMEOUT_S = 30.0
POLL_RETRIES = 4  # fallas seguidas del polling (red, 5xx) antes de rendirse y abortar la corrida
_FAILED = {"FAILED", "ABORTED", "ABORTING", "TIMED-OUT"}
# Corrida arrancada y todavía no consumida: si algo falla de nuestro lado (polling, bajar los items,
# el worker que se reinicia), la próxima búsqueda igual la reusa en vez de pagar otra. Va a Redis.
RUN_CACHE_KEY = "apify:maps:corrida"
RUN_CACHE_TTL_S = 24 * 60 * 60


class ApifyMapsError(Exception):
    """Error hablando con Apify (HTTP, corrida fallida, timeout, respuesta inválida)."""


class _CorridaPerdida(ApifyMapsError):
    """La corrida terminó mal en Apify o se abortó: no se puede reusar."""


class ApifyMapsNotConfigured(ApifyMapsError):
    """Falta `APIFY_TOKEN`: no se hace ninguna request."""


class ApifyMapsBudgetExceeded(BudgetExceeded):
    """`core.costs.allow` negó la corrida."""


def estimate_usd(n_searches: int, max_per_search: int) -> float:
    return START_FEE_USD + n_searches * max_per_search * PLACE_USD


def _search_string(target: Any) -> str:
    return f"{target.rubro} en {target.localidad}"


class _FueraDeZona(Exception):
    """El item no está en el pueblo buscado (o no es un comercio)."""


def _fuera_de_zona(raw: dict[str, Any], localidad: str) -> str:
    """Motivo por el que se descarta el item, o `""` si está en la zona. Campos del
    actor: `city`, `state` y `address` (ver docstring del módulo)."""
    if zona.listado_sin_negocio(str(raw.get("title") or ""), localidad, str(raw.get("categoryName") or "")):
        return "listado sin negocio"
    ok, motivo = zona.en_zona(
        localidad,
        city=str(raw.get("city") or ""),
        state=str(raw.get("state") or ""),
        address=str(raw.get("address") or ""),
    )
    return "" if ok else motivo


def _parse_item(raw: Any, by_search: dict[str, Any]) -> ct.PlaceData | None:
    if not isinstance(raw, dict) or raw.get("error"):
        return None
    place_id = raw.get("placeId")
    if not place_id or raw.get("permanentlyClosed"):
        return None
    target = by_search.get(str(raw.get("searchString") or "").strip().lower())
    if target is not None:
        motivo = _fuera_de_zona(raw, target.localidad)
        if motivo:
            logger.info("Apify Maps: descartado %r (%s)", raw.get("title"), motivo)
            raise _FueraDeZona(motivo)
    score, count = raw.get("totalScore"), raw.get("reviewsCount")
    category = raw.get("categoryName")
    return ct.PlaceData(
        place_id=str(place_id),
        nombre=str(raw.get("title") or place_id),
        direccion=str(raw.get("address") or ""),
        telefono=str(raw.get("phone") or ""),
        web=str(raw.get("website") or ""),
        rating=float(score) if isinstance(score, (int, float)) else None,
        user_rating_count=int(count) if isinstance(count, (int, float)) else None,
        types=[str(category)] if category else [],
        rubro=target.rubro if target is not None else "",
        localidad=target.localidad if target is not None else "",
    )


class ApifyMapsClient:
    """Cliente del actor. `http`, `sleep` y los tiempos se inyectan en tests."""

    def __init__(
        self,
        api_token: str | None = None,
        *,
        http: httpx.Client | None = None,
        max_per_search: int | None = None,
        poll_interval: float | None = None,
        timeout_s: float | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.api_token = api_token if api_token is not None else getattr(settings, "APIFY_TOKEN", "")
        self.http = http or httpx.Client(timeout=HTTP_TIMEOUT_S)
        self.max_per_search = max(
            1,
            int(
                max_per_search
                if max_per_search is not None
                else getattr(settings, "APIFY_MAPS_MAX_PER_SEARCH", DEFAULT_MAX_PER_SEARCH)
            ),
        )
        self.poll_interval = float(
            poll_interval
            if poll_interval is not None
            else getattr(settings, "APIFY_MAPS_POLL_INTERVAL", DEFAULT_POLL_INTERVAL_S)
        )
        self.timeout_s = float(
            timeout_s if timeout_s is not None else getattr(settings, "APIFY_MAPS_TIMEOUT_S", DEFAULT_TIMEOUT_S)
        )
        self.sleep = sleep
        self.last_descartados = 0  # items fuera de zona de la última `search` (10.D2)
        self.last_salteados = 0  # items ilegibles o filas que no se pudieron guardar (última corrida)

    # -- HTTP --

    def _call(self, method: str, url: str, **kwargs: Any) -> Any:
        try:
            response = self.http.request(
                method, url, headers={"Authorization": f"Bearer {self.api_token}"}, **kwargs
            )
        except httpx.HTTPError as exc:
            # No se incluye `exc`: podría arrastrar la URL/headers.
            raise ApifyMapsError(f"Apify: error de red ({type(exc).__name__})") from None
        if response.status_code >= 400:
            raise ApifyMapsError(f"Apify respondió {response.status_code}")
        try:
            return response.json()
        except ValueError:
            raise ApifyMapsError("Apify: respuesta no es JSON") from None

    def _abort(self, run_id: str) -> None:
        try:
            self._call("POST", ABORT_URL.format(run_id=run_id))
        except ApifyMapsError:
            logger.warning("Apify Maps: no se pudo abortar la corrida %s", run_id)

    def _wait(self, run_id: str) -> dict[str, Any]:
        """Espera la corrida. Un error al consultarla (red, 5xx) se reintenta con espera creciente;
        después de `POLL_RETRIES` seguidos, o pasado `timeout_s`, se aborta (si no, sigue corriendo
        y cobrando sola) y se levanta `_CorridaPerdida`."""
        started, waited, fallas = time.monotonic(), 0.0, 0
        while True:
            try:
                data = (self._call("GET", RUN_URL.format(run_id=run_id)) or {}).get("data") or {}
                fallas = 0
            except ApifyMapsError as exc:
                fallas += 1
                logger.warning("Apify Maps: no pude consultar la corrida (%s, intento %s)", exc, fallas)
                if fallas > POLL_RETRIES:
                    self._abort(run_id)
                    raise _CorridaPerdida(f"Apify: no pude consultar la corrida ({exc}); corrida abortada") from None
                data = {}
            status = data.get("status")
            if status == "SUCCEEDED":
                return data
            if status in _FAILED:
                raise _CorridaPerdida(f"Apify: la corrida terminó en {status}")
            if max(time.monotonic() - started, waited) >= self.timeout_s:
                self._abort(run_id)
                raise _CorridaPerdida(f"Apify: se acabó el tiempo de espera ({int(self.timeout_s)} s); corrida abortada")
            pause = self.poll_interval * 2 ** min(fallas, 4) if fallas else self.poll_interval
            self.sleep(pause)
            waited += pause

    # -- API --

    def search(self, targets: Iterable[Any]) -> list[ct.PlaceData]:
        """Una sola corrida del actor para todos los targets. Deduplica por `place_id`."""
        targets = list(targets)
        if not self.api_token:
            logger.error("Apify Maps: falta APIFY_TOKEN; no se hace la request")
            raise ApifyMapsNotConfigured("falta APIFY_TOKEN en .env")
        if not targets:
            return []
        estimate = estimate_usd(len(targets), self.max_per_search)
        if not costs.allow(PROVIDER, estimate):
            logger.warning("Apify Maps: core.costs.allow() negó la corrida (techo del mes)")
            raise ApifyMapsBudgetExceeded("presupuesto del mes agotado (core.costs)")
        by_search = {_search_string(t).strip().lower(): t for t in targets}
        body = {
            "searchStringsArray": [_search_string(t) for t in targets],
            "maxCrawledPlacesPerSearch": self.max_per_search,
            "language": "es",
        }
        firma = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        pendiente = cache.get(RUN_CACHE_KEY) or {}
        reusada = pendiente.get("firma") == firma and bool(pendiente.get("run_id"))
        if reusada:
            # Una corrida igual ya se pagó y no se llegó a usar: se reusa (su costo ya se registró).
            run_id, tracked = pendiente["run_id"], True
            logger.info("Apify Maps: reuso la corrida %s, que quedó sin usar", run_id)
        else:
            run = (self._call("POST", RUNS_URL, json=body) or {}).get("data") or {}
            run_id = run.get("id")
            if not run_id:
                raise ApifyMapsError("Apify: respuesta inesperada al arrancar")
            cache.set(RUN_CACHE_KEY, {"run_id": run_id, "firma": firma}, RUN_CACHE_TTL_S)
            # Arrancó: de acá en más cualquier falla (polling, dataset, items) registra la estimación
            # completa (el costo real no se conoce y la corrida ya se paga).
            tracked = False
        try:
            run = self._wait(run_id)
            dataset_id = run.get("defaultDatasetId")
            if not dataset_id:
                raise ApifyMapsError("Apify: la corrida no trae dataset")
            items = self._call("GET", ITEMS_URL.format(dataset_id=dataset_id), params={"format": "json", "clean": "true"})
            if not isinstance(items, list):
                raise ApifyMapsError("Apify: respuesta inesperada")
            if not reusada:
                costs.track(
                    PROVIDER,
                    "maps_search",
                    START_FEE_USD + len(items) * PLACE_USD,
                    searches=len(targets),
                    places=len(items),
                    status="ok",
                )
            tracked = True
            cache.delete(RUN_CACHE_KEY)  # consumida
        except _CorridaPerdida:
            cache.delete(RUN_CACHE_KEY)  # terminó mal o se abortó: la próxima arranca otra
            raise
        finally:
            if not tracked:
                costs.track(PROVIDER, "maps_search", estimate, searches=len(targets), status="failed")
        out: dict[str, ct.PlaceData] = {}
        self.last_descartados = 0
        self.last_salteados = 0
        for raw in items:
            try:
                place = _parse_item(raw, by_search)
            except _FueraDeZona:
                self.last_descartados += 1
                continue
            except Exception:  # un item raro no tira una corrida ya paga
                logger.exception("Apify Maps: item ilegible; se saltea")
                self.last_salteados += 1
                continue
            if place is not None:
                out.setdefault(place.place_id, place)
        return list(out.values())


def _repo(repo):
    if repo is not None:
        return repo
    from core.contracts.registry import get_lead_repository

    return get_lead_repository()


def run_targets(targets: Iterable[Any], *, client: ApifyMapsClient | None = None, repo=None) -> list[ct.Lead]:
    """Una corrida para todos los `SearchTarget` + `upsert_from_place` de cada resultado.

    Idempotente (upsert por `place_id`, nunca pisa estado ni score). Actualiza
    `last_run_at` / `last_results` de cada target.
    """
    targets = list(targets)
    repo = _repo(repo)
    client = client or ApifyMapsClient()
    places = client.search(targets)
    leads = []
    for place in places:  # una fila que no se puede guardar no pierde el resto (la corrida ya se pagó)
        try:
            leads.append(repo.upsert_from_place(place))
        except Exception:
            logger.exception("Apify Maps: no se pudo guardar %s; se sigue con el resto", place.place_id)
            client.last_salteados = getattr(client, "last_salteados", 0) + 1
    now = timezone.now()
    for target in targets:
        if getattr(target, "pk", None):
            n = sum(1 for p in places if (p.rubro, p.localidad) == (target.rubro, target.localidad))
            type(target).objects.filter(pk=target.pk).update(last_run_at=now, last_results=n)
    logger.info(
        "Apify Maps: %s búsquedas -> %s resultados (descartados fuera de zona: %s)",
        len(targets), len(places), getattr(client, "last_descartados", 0),
    )
    return leads
