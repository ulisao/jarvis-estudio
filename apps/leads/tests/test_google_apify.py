"""Búsqueda en Google vía Apify (leads-ig): request, costo y candidatos. Apify mockeado con respx."""

import json
import logging
from pathlib import Path

import httpx
import pytest
import respx

from core import costs
from core.contracts import BudgetExceeded
from core.costs.models import ApiCost

from apps.leads import google_apify
from apps.leads.google_apify import (
    ApifyGoogleSearch,
    CandidatoIG,
    GoogleSearchError,
    GoogleSearchNotConfigured,
    ResultadoGoogle,
)

FIX = Path(__file__).parent / "fixtures"
SERP = json.loads((FIX / "apify_google_instagram.json").read_text("utf-8"))
TOKEN = "apify_api_SECRETO_ficticio"
CONSULTA = '"Panadería La Espiga" Marcos Juárez site:instagram.com'


@pytest.fixture(autouse=True)
def token(settings, db):
    settings.APIFY_TOKEN = TOKEN


@pytest.fixture
def apify():
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as mock:
        mock.run = mock.post(google_apify.RUN_SYNC_URL).mock(return_value=httpx.Response(200, json=SERP))
        yield mock


def test_buscar_manda_una_pagina_en_argentina_y_cobra(apify):
    resultados = ApifyGoogleSearch().buscar(CONSULTA)
    assert len(resultados) == 5
    assert resultados[0] == ResultadoGoogle(
        "https://www.instagram.com/laespiga.mj/",
        "Panadería La Espiga (@laespiga.mj) • Instagram photos and videos",
        "1520 seguidores · 312 seguidos · 240 publicaciones · Pan artesanal en Marcos Juárez.",
    )
    req = apify.run.calls.last.request
    assert req.headers["Authorization"] == f"Bearer {TOKEN}"
    assert json.loads(req.content) == {
        "queries": CONSULTA,
        "maxPagesPerQuery": 1,
        "countryCode": "ar",
        "languageCode": "es",
        "mobileResults": False,
        "includeUnfilteredResults": False,
        "saveHtml": False,
        "saveHtmlToKeyValueStore": False,
        "maximumLeadsEnrichmentRecords": 0,
    }
    row = ApiCost.objects.get(proveedor="apify")
    assert row.concepto == "google_search"
    assert float(row.usd) == pytest.approx(0.0055)
    assert row.metadata == {"consulta": CONSULTA, "resultados": 5, "status": "ok"}


def test_precio_verificado():
    # pricingInfos del actor (plan Free, 2026-03-04): arranque 0,001 + página 0,0045.
    assert google_apify.ESTIMATE_USD == pytest.approx(0.001 + 0.0045)


def test_sin_token_no_hace_request(settings, apify):
    settings.APIFY_TOKEN = ""
    with pytest.raises(GoogleSearchNotConfigured):
        ApifyGoogleSearch().buscar(CONSULTA)
    assert not apify.run.called


def test_sin_presupuesto_no_hace_request(apify, monkeypatch):
    vistos = []
    monkeypatch.setattr(costs, "allow", lambda proveedor, est=0: vistos.append((proveedor, est)) or False)
    with pytest.raises(BudgetExceeded):
        ApifyGoogleSearch().buscar(CONSULTA)
    assert vistos == [("apify", google_apify.ESTIMATE_USD)]
    assert not apify.run.called and not ApiCost.objects.exists()


@pytest.mark.parametrize(
    "respuesta, estado",
    [
        (httpx.Response(500, text=f"boom {TOKEN}"), "http_500"),
        (httpx.Response(408, text="run-sync timeout"), "http_408"),
        (httpx.Response(200, text="no es json"), "json_invalido"),
        (httpx.Response(200, json={"no": "es lista"}), "error"),
    ],
)
def test_si_llego_a_apify_registra_el_costo_aunque_falle(apify, caplog, respuesta, estado):
    apify.run.mock(return_value=respuesta)
    with caplog.at_level(logging.DEBUG), pytest.raises(GoogleSearchError) as exc:
        ApifyGoogleSearch().buscar(CONSULTA)
    assert TOKEN not in str(exc.value) and TOKEN not in caplog.text
    row = ApiCost.objects.get(proveedor="apify")
    assert row.usd > 0 and row.metadata["status"] == estado


def test_timeout_de_lectura_registra_el_costo(apify):
    apify.run.mock(side_effect=httpx.ReadTimeout("lento"))
    with pytest.raises(GoogleSearchError):
        ApifyGoogleSearch().buscar(CONSULTA)
    assert ApiCost.objects.get(proveedor="apify").metadata["status"] == "sin_respuesta"


def test_sin_conexion_no_registra_costo(apify):
    apify.run.mock(side_effect=httpx.ConnectError(f"sin red {TOKEN}"))
    with pytest.raises(GoogleSearchError) as exc:
        ApifyGoogleSearch().buscar(CONSULTA)
    assert TOKEN not in str(exc.value)
    assert not ApiCost.objects.exists()


def test_sin_resultados_organicos(apify):
    apify.run.mock(return_value=httpx.Response(200, json=[{"organicResults": []}, "raro", {"organicResults": None}]))
    assert ApifyGoogleSearch().buscar(CONSULTA) == []
    assert ApiCost.objects.get().metadata["resultados"] == 0


# --- consulta y candidatos ---------------------------------------------------------


def test_consulta_instagram():
    assert google_apify.consulta_instagram("Panadería La Espiga", "Marcos Juárez, Córdoba") == CONSULTA
    assert google_apify.consulta_instagram(' Bar "El  Gaucho" ', "") == '"Bar El Gaucho" site:instagram.com'


def test_candidatos_solo_perfiles_sin_repetir_y_con_el_nombre_del_titulo(apify):
    candidatos = google_apify.candidatos_instagram(ApifyGoogleSearch().buscar(CONSULTA))
    assert candidatos == [
        CandidatoIG("laespiga.mj", "Panadería La Espiga", SERP[0]["organicResults"][0]["description"]),
        CandidatoIG("panaderialaespiga", "La Espiga", SERP[0]["organicResults"][2]["description"]),
    ]


@pytest.mark.parametrize(
    "titulo, nombre",
    [
        ("Panadería La Espiga (@laespiga.mj) • Instagram photos and videos", "Panadería La Espiga"),
        ("La Espiga (@panaderialaespiga) • Fotos y videos de Instagram", "La Espiga"),
        ("Panadería La Espiga | Marcos Juárez - Instagram", "Panadería La Espiga"),
        ("Bar El Gaucho on Instagram: \"Viernes de peña\"", "Bar El Gaucho"),
        ("Gimnasio Leones", "Gimnasio Leones"),
        ("", ""),
    ],
)
def test_nombre_del_titulo(titulo, nombre):
    assert google_apify.nombre_del_titulo(titulo) == nombre
