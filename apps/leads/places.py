"""Cliente de Google Places API (New) (1.D2).

Uso (lo que llama 1.D4):

    from apps.leads import places

    for target in SearchTarget.objects.filter(activo=True):
        try:
            leads = places.run_search(target)          # Text Search + upsert
        except places.PlacesQuotaExceeded:
            break                                      # cupo del mes o presupuesto: cortar
    lead = places.refresh_place(place_id)              # Place Details + upsert (o None)

Reglas:
- Field mask mínima (sin fotos ni reviews). SKU: Text Search / Place Details
  *Enterprise* (por teléfono, web, rating), 1.000 gratis por mes cada uno.
- Contador mensual: cada request HTTP a Google (búsqueda, página extra o detalle) se
  registra con `core.costs.track("google_places", ...)` con `usd=0` y
  `metadata={"requests": 1, "sku": ...}`. El contador = filas `ApiCost` de
  `google_places` del mes (Córdoba). Con `PLACES_MONTHLY_REQUEST_LIMIT` (900) o más,
  no se hacen más requests.
- Antes de cada request, `costs.allow("google_places", 0)` (corta a USD 9 del mes).
- Sin cupo / sin presupuesto -> `PlacesQuotaExceeded` (subclase de `BudgetExceeded`).
  Sin `GOOGLE_PLACES_KEY` -> `PlacesNotConfigured`. Ninguna de las dos hace request.
- Error HTTP de Google -> `PlacesError` (la request igual se cuenta).
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Iterable

import httpx
from django.conf import settings
from django.utils import timezone

from core import costs
from core.contracts import types as ct
from core.contracts.ports import BudgetExceeded

logger = logging.getLogger(__name__)

__all__ = [
    "PlacesClient",
    "PlacesError",
    "PlacesNotConfigured",
    "PlacesQuotaExceeded",
    "SEARCH_FIELD_MASK",
    "DETAILS_FIELD_MASK",
    "search",
    "get_place",
    "run_search",
    "run_targets",
    "refresh_place",
    "requests_this_month",
    "remaining_requests",
    "monthly_limit",
]

SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
DETAILS_URL = "https://places.googleapis.com/v1/places/{place_id}"

_FIELDS = (
    "id",
    "displayName",
    "formattedAddress",
    "nationalPhoneNumber",
    "websiteUri",
    "rating",
    "userRatingCount",
    "types",
)
SEARCH_FIELD_MASK = ",".join(f"places.{f}" for f in _FIELDS)
DETAILS_FIELD_MASK = ",".join(_FIELDS)

SKU_TEXT_SEARCH = "text_search_enterprise"
SKU_DETAILS = "place_details_enterprise"
DEFAULT_MONTHLY_LIMIT = 900
DEFAULT_MAX_PAGES = 1
TIMEOUT_S = 15.0
PROVIDER = "google_places"


class PlacesError(Exception):
    """Error hablando con Places (HTTP no 2xx, respuesta inválida, red)."""


class PlacesNotConfigured(PlacesError):
    """Falta `GOOGLE_PLACES_KEY`: no se hace ninguna request."""


class PlacesQuotaExceeded(BudgetExceeded):
    """Se llegó al cupo mensual de requests o `core.costs.allow` dijo que no."""


# --- Contador -------------------------------------------------------------------


def monthly_limit() -> int:
    return int(getattr(settings, "PLACES_MONTHLY_REQUEST_LIMIT", DEFAULT_MONTHLY_LIMIT))


def requests_this_month(now: datetime | None = None) -> int:
    """Requests a Places registradas en el mes calendario de Córdoba."""
    from core.costs.models import ApiCost

    start, end = costs.month_bounds(now)
    return ApiCost.objects.filter(proveedor=PROVIDER, fecha__gte=start, fecha__lt=end).count()


def remaining_requests(now: datetime | None = None) -> int:
    return max(monthly_limit() - requests_this_month(now), 0)


# --- Parseo ---------------------------------------------------------------------


def _parse_place(raw: dict[str, Any], rubro: str = "", localidad: str = "") -> ct.PlaceData | None:
    place_id = raw.get("id")
    if not place_id:
        return None
    display = raw.get("displayName") or {}
    nombre = display.get("text", "") if isinstance(display, dict) else str(display)
    rating = raw.get("rating")
    count = raw.get("userRatingCount")
    return ct.PlaceData(
        place_id=str(place_id),
        nombre=nombre or str(place_id),
        direccion=raw.get("formattedAddress", "") or "",
        telefono=raw.get("nationalPhoneNumber", "") or "",
        web=raw.get("websiteUri", "") or "",
        rating=float(rating) if rating is not None else None,
        user_rating_count=int(count) if count is not None else None,
        types=list(raw.get("types") or []),
        rubro=rubro,
        localidad=localidad,
    )


# --- Cliente --------------------------------------------------------------------


class PlacesClient:
    """Cliente HTTP de Places (New). `http` se inyecta en tests (o se usa respx)."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        http: httpx.Client | None = None,
        max_pages: int | None = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else getattr(settings, "GOOGLE_PLACES_KEY", "")
        self.http = http or httpx.Client(timeout=TIMEOUT_S)
        self.max_pages = max(
            1, int(max_pages if max_pages is not None else getattr(settings, "PLACES_MAX_PAGES", DEFAULT_MAX_PAGES))
        )

    # -- guardas --

    def _check_can_request(self) -> None:
        if not self.api_key:
            logger.error("Places: falta GOOGLE_PLACES_KEY; no se hace la request")
            raise PlacesNotConfigured("falta GOOGLE_PLACES_KEY en .env")
        used, limit = requests_this_month(), monthly_limit()
        if used >= limit:
            logger.warning("Places: cupo mensual agotado (%s/%s)", used, limit)
            raise PlacesQuotaExceeded(f"cupo mensual de Places agotado ({used}/{limit} requests)")
        if not costs.allow(PROVIDER, 0):
            logger.warning("Places: core.costs.allow() negó la request (techo del mes)")
            raise PlacesQuotaExceeded("presupuesto del mes agotado (core.costs)")

    def _request(self, method: str, url: str, *, concepto: str, sku: str, **kwargs: Any) -> dict[str, Any]:
        self._check_can_request()
        headers = {"X-Goog-Api-Key": self.api_key, **kwargs.pop("headers", {})}
        try:
            response = self.http.request(method, url, headers=headers, **kwargs)
        except httpx.HTTPError as exc:
            raise PlacesError(f"Places: error de red: {exc}") from exc
        # Se cuenta toda request que Google respondió (aunque sea error): conservador.
        costs.track(
            PROVIDER, concepto, 0, requests=1, sku=sku, status=response.status_code
        )
        if response.status_code == 404:
            return {"_not_found": True}
        if response.status_code >= 400:
            raise PlacesError(f"Places {response.status_code}: {response.text[:300]}")
        try:
            return response.json()
        except ValueError as exc:
            raise PlacesError("Places: respuesta no es JSON") from exc

    # -- API --

    def search(self, rubro: str, localidad: str) -> list[ct.PlaceData]:
        """Text Search `"{rubro} en {localidad}"`. Deduplica por `place_id`."""
        paginate = self.max_pages > 1
        field_mask = SEARCH_FIELD_MASK + (",nextPageToken" if paginate else "")
        body: dict[str, Any] = {
            "textQuery": f"{rubro} en {localidad}",
            "languageCode": "es",
            "regionCode": "AR",
        }
        out: dict[str, ct.PlaceData] = {}
        for page in range(self.max_pages):
            data = self._request(
                "POST",
                SEARCH_URL,
                concepto="text_search",
                sku=SKU_TEXT_SEARCH,
                headers={"X-Goog-FieldMask": field_mask},
                json=body,
            )
            for raw in data.get("places") or []:
                place = _parse_place(raw, rubro, localidad)
                if place is not None:
                    out.setdefault(place.place_id, place)
            token = data.get("nextPageToken")
            if not paginate or not token or page + 1 >= self.max_pages:
                break
            body = {**body, "pageToken": token}
        return list(out.values())

    def get_place(self, place_id: str) -> ct.PlaceData | None:
        """Place Details por `place_id`. `None` si Google ya no lo conoce (404).

        `rubro` y `localidad` quedan vacíos: `upsert_from_place` conserva los del lead.
        """
        data = self._request(
            "GET",
            DETAILS_URL.format(place_id=place_id),
            concepto="place_details",
            sku=SKU_DETAILS,
            headers={"X-Goog-FieldMask": DETAILS_FIELD_MASK},
            params={"languageCode": "es", "regionCode": "AR"},
        )
        if data.get("_not_found"):
            logger.info("Places: place_id %s no encontrado (404)", place_id)
            return None
        return _parse_place(data)


# --- Funciones de módulo (lo que usa 1.D4) --------------------------------------


def search(rubro: str, localidad: str, *, client: PlacesClient | None = None) -> list[ct.PlaceData]:
    return (client or PlacesClient()).search(rubro, localidad)


def get_place(place_id: str, *, client: PlacesClient | None = None) -> ct.PlaceData | None:
    return (client or PlacesClient()).get_place(place_id)


def _repo(repo):
    if repo is not None:
        return repo
    from core.contracts.registry import get_lead_repository

    return get_lead_repository()


def run_search(target, *, client: PlacesClient | None = None, repo=None) -> list[ct.Lead]:
    """Busca un `SearchTarget` y hace `upsert_from_place` de cada resultado.

    Idempotente: correrlo dos veces no duplica leads (upsert por `place_id`, nunca pisa
    estado ni score). Actualiza `target.last_run_at` / `last_results`.
    """
    repo = _repo(repo)
    places = search(target.rubro, target.localidad, client=client)
    leads = []
    for place in places:  # una fila que no se puede guardar no pierde el resto (la búsqueda ya se pagó)
        try:
            leads.append(repo.upsert_from_place(place))
        except Exception:
            logger.exception("Places: no se pudo guardar %s; se sigue con el resto", place.place_id)
            if client is not None:
                client.last_salteados = getattr(client, "last_salteados", 0) + 1
    if getattr(target, "pk", None):
        type(target).objects.filter(pk=target.pk).update(
            last_run_at=timezone.now(), last_results=len(places)
        )
    logger.info("Places: %s -> %s resultados", target, len(places))
    return leads


def run_targets(targets: Iterable, *, client: PlacesClient | None = None, repo=None) -> list[ct.Lead]:
    """Corre varios `SearchTarget`; si se agota el cupo, corta y devuelve lo que hubo."""
    client = client or PlacesClient()
    out: list[ct.Lead] = []
    for target in targets:
        try:
            out.extend(run_search(target, client=client, repo=repo))
        except PlacesQuotaExceeded:
            logger.warning("Places: cupo agotado; se corta la corrida")
            break
    return out


def refresh_place(place_id: str, *, client: PlacesClient | None = None, repo=None) -> ct.Lead | None:
    """Place Details + `upsert_from_place` (refresco de 1.D4). `None` si hubo 404."""
    place = get_place(place_id, client=client)
    if place is None:
        return None
    return _repo(repo).upsert_from_place(place)
