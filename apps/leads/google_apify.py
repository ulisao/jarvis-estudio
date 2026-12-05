"""Búsqueda en Google vía Apify para encontrar el Instagram de un lead (leads-ig).

Uso (lo que llama `ig_enriquecer`):

    resultados = ApifyGoogleSearch().buscar(consulta_instagram(lead.nombre, lead.localidad))
    candidatos = candidatos_instagram(resultados)   # perfiles de Instagram, sin repetir

Actor `apify/google-search-scraper`, endpoint síncrono
`POST /v2/acts/apify~google-search-scraper/run-sync-get-dataset-items`. Input y precio verificados
el 2026-10-29 en https://apify.com/apify/google-search-scraper (README e input-schema) y en
`GET https://api.apify.com/v2/acts/apify~google-search-scraper` (`pricingInfos` vigente desde el
2026-03-04):

- Input: `queries` (string, una búsqueda por línea; acepta operadores como `site:`),
  `maxPagesPerQuery` (~10 resultados por página), `countryCode` (`gl`), `languageCode` (`hl`),
  `mobileResults`, `includeUnfilteredResults`, `saveHtml`, `saveHtmlToKeyValueStore` (default
  true: se apaga) y `maximumLeadsEnrichmentRecords` (0 = sin el add-on pago de leads). Los
  add-ons de IA (`aiOverview`, `aiModeSearch`, `perplexitySearch`, `chatGptSearch`...) vienen
  apagados y no se mandan. `resultsPerPage` ya no existe (Google sacó `num`).
- Output: un item por página de resultados, con `organicResults[]` (`title`, `url`,
  `displayedUrl`, `description`, `position`).
- Precio (pay-per-event, plan Free): USD 0,001 por arranque (`actor-start`) + USD 0,0045 por
  página de resultados (`search-page-scraped`), sin cobro por uso de la plataforma. Una búsqueda
  de una página = USD 0,0055 (`ESTIMATE_USD`): se usa para `allow` y para `track` (la respuesta
  síncrona no trae el costo).

Reglas (como `instagram.py`): `costs.allow("apify", ...)` antes; `costs.track` si el request llegó a
Apify, aunque después falle (el actor corrió y cobra); con error de conexión no se registra. El
token va solo en el header `Authorization`; nunca en mensajes ni logs. Los links de los resultados
no se abren: solo se lee de ellos el usuario de Instagram.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Iterable

import httpx
from django.conf import settings

from core import costs
from core.contracts.ports import BudgetExceeded

from .instagram import usuario_de_url

logger = logging.getLogger(__name__)

__all__ = [
    "ApifyGoogleSearch",
    "CandidatoIG",
    "GoogleSearchError",
    "GoogleSearchNotConfigured",
    "ResultadoGoogle",
    "candidatos_instagram",
    "consulta_instagram",
    "nombre_del_titulo",
]

PROVIDER = "apify"
ACTOR = "apify~google-search-scraper"
RUN_SYNC_URL = f"https://api.apify.com/v2/acts/{ACTOR}/run-sync-get-dataset-items"
START_USD = 0.001  # evento `actor-start`, plan Free
PAGE_USD = 0.0045  # evento `search-page-scraped`, plan Free
PAGINAS = 1
ESTIMATE_USD = round(START_USD + PAGINAS * PAGE_USD, 6)  # 0.0055
TIMEOUT_S = 120.0
PAIS = "ar"
IDIOMA = "es"


class GoogleSearchError(Exception):
    """Error hablando con Apify (HTTP, red, respuesta inválida)."""


class GoogleSearchNotConfigured(GoogleSearchError):
    """Falta `APIFY_TOKEN`: no se hace ninguna request."""


@dataclass(frozen=True)
class ResultadoGoogle:
    url: str
    titulo: str = ""
    descripcion: str = ""


@dataclass(frozen=True)
class CandidatoIG:
    """Un perfil de Instagram que apareció en Google. `nombre`: el nombre visible del título."""

    usuario: str
    nombre: str = ""
    descripcion: str = ""


def consulta_instagram(nombre: str, localidad: str) -> str:
    """`"<nombre>" <pueblo> site:instagram.com`; el pueblo es lo de antes de la coma de la localidad."""
    nombre = " ".join(str(nombre or "").replace('"', " ").split())
    pueblo = " ".join(str(localidad or "").split(",")[0].split())
    partes = [f'"{nombre}"' if nombre else "", pueblo, "site:instagram.com"]
    return " ".join(p for p in partes if p)


_TITULO_CON_USUARIO = re.compile(r"^(.*?)\s*\(@[\w.]+\)")
_TITULO_CORTE = re.compile(r"\s+[•|·\-–—]\s+|\s+(?:on|en)\s+Instagram\b", re.IGNORECASE)


def nombre_del_titulo(titulo: str) -> str:
    """`"La Espiga (@laespiga.mj) • Instagram photos and videos"` -> `"La Espiga"`."""
    titulo = " ".join(str(titulo or "").split())
    match = _TITULO_CON_USUARIO.match(titulo)
    if match and match.group(1).strip():
        return match.group(1).strip()
    return _TITULO_CORTE.split(titulo, maxsplit=1)[0].strip()


def candidatos_instagram(resultados: Iterable[ResultadoGoogle]) -> list[CandidatoIG]:
    """Los perfiles de Instagram de los resultados, en orden y sin repetir (posts, reels sueltos,
    explore y lo que no es Instagram se saltean: `instagram.usuario_de_url`)."""
    out: list[CandidatoIG] = []
    vistos: set[str] = set()
    for resultado in resultados:
        usuario = usuario_de_url(resultado.url)
        if not usuario or usuario in vistos:
            continue
        vistos.add(usuario)
        out.append(CandidatoIG(usuario, nombre_del_titulo(resultado.titulo), resultado.descripcion))
    return out


def _parse(items: Any) -> list[ResultadoGoogle]:
    if not isinstance(items, list):
        raise GoogleSearchError("Apify: respuesta inesperada")
    out: list[ResultadoGoogle] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        for raw in item.get("organicResults") or []:
            if isinstance(raw, dict) and isinstance(raw.get("url"), str) and raw["url"]:
                out.append(ResultadoGoogle(raw["url"], str(raw.get("title") or ""), str(raw.get("description") or "")))
    return out


class ApifyGoogleSearch:
    """Cliente del actor. `http` se inyecta en tests (o se usa respx)."""

    def __init__(self, api_token: str | None = None, *, http: httpx.Client | None = None) -> None:
        self.api_token = api_token if api_token is not None else getattr(settings, "APIFY_TOKEN", "")
        self.http = http or httpx.Client(timeout=TIMEOUT_S)

    @staticmethod
    def _input(consulta: str) -> dict[str, Any]:
        return {
            "queries": consulta,
            "maxPagesPerQuery": PAGINAS,
            "countryCode": PAIS,
            "languageCode": IDIOMA,
            "mobileResults": False,
            "includeUnfilteredResults": False,
            "saveHtml": False,
            "saveHtmlToKeyValueStore": False,
            "maximumLeadsEnrichmentRecords": 0,
        }

    def buscar(self, consulta: str) -> list[ResultadoGoogle]:
        """Resultados orgánicos de una página de Google. Lanza `GoogleSearchNotConfigured`,
        `BudgetExceeded` o `GoogleSearchError`."""
        consulta = str(consulta or "").strip()
        if not self.api_token:
            logger.error("Google (Apify): falta APIFY_TOKEN; no se hace la request")
            raise GoogleSearchNotConfigured("falta APIFY_TOKEN en .env")
        if not costs.allow(PROVIDER, ESTIMATE_USD):
            logger.warning("Google (Apify): core.costs.allow() negó la búsqueda (techo del mes)")
            raise BudgetExceeded("presupuesto del mes agotado (core.costs)")
        status, n = "error", 0
        try:
            try:
                response = self.http.post(
                    RUN_SYNC_URL,
                    headers={"Authorization": f"Bearer {self.api_token}"},
                    json=self._input(consulta),
                    timeout=TIMEOUT_S,
                )
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                status = "sin_conexion"
                raise GoogleSearchError(f"Apify: error de red ({type(exc).__name__})") from None
            except httpx.HTTPError as exc:
                # No se incluye `exc`: podría arrastrar la URL/headers.
                status = "sin_respuesta"
                raise GoogleSearchError(f"Apify: error de red ({type(exc).__name__})") from None
            if response.status_code >= 400:
                status = f"http_{response.status_code}"
                raise GoogleSearchError(f"Apify respondió {response.status_code}")
            try:
                items = response.json()
            except ValueError:
                status = "json_invalido"
                raise GoogleSearchError("Apify: respuesta no es JSON") from None
            resultados = _parse(items)
            status, n = "ok", len(resultados)
            return resultados
        finally:
            # El actor corrió (y cobra) si el request llegó, aunque después falle algo.
            if status != "sin_conexion":
                costs.track(PROVIDER, "google_search", ESTIMATE_USD, consulta=consulta[:200], resultados=n, status=status)
