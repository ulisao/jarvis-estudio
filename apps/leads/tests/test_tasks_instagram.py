"""Tareas del Instagram automático (leads-ig): una por lead, el resumen y el enganche con la prospección."""

from datetime import timedelta
from decimal import Decimal

import pytest
from celery.exceptions import SoftTimeLimitExceeded
from django.core.cache import cache
from django.utils import timezone
from freezegun import freeze_time

from core import costs
from core.contracts import BudgetExceeded, registry
from core.contracts.fakes import FakeNotifier
from core.contracts.ports import InstagramError
from core.costs.models import ApiCost

from apps.leads import ig_enriquecer, tasks
from apps.leads.google_apify import GoogleSearchNotConfigured
from apps.leads.ig_enriquecer import Resultado
from apps.leads.instagram import InstagramNotConfigured
from apps.leads.models import Lead


@pytest.fixture(autouse=True)
def entorno(db, settings):
    settings.APIFY_TOKEN = "token-ficticio"
    settings.IG_AUTO_ACTIVO = True
    settings.PANEL_BASE_URL = "https://panel.ejemplo.com"
    cache.clear()
    with registry.override("notifier", FakeNotifier()) as notifier:
        yield notifier
    cache.clear()


@pytest.fixture
def enriquecidos(monkeypatch):
    """Reemplaza `ig_enriquecer.enriquecer`: anota los ids y devuelve `confirmado`."""
    vistos = []

    def falso(lead_id, *, usuario="", forzar=False, **kw):
        vistos.append((lead_id, usuario, forzar))
        return Resultado(lead_id, "confirmado", f"Lead {lead_id}", "laespiga.mj", "google", 80)

    monkeypatch.setattr(ig_enriquecer, "enriquecer", falso)
    return vistos


def lead(nombre="Panadería La Espiga", **campos):
    return Lead.objects.create(nombre=nombre, **campos)


# --- tarea por lead ---------------------------------------------------------------------------


def test_registradas_con_su_nombre():
    from core.celery import app

    assert tasks.enriquecer_instagram.name == "apps.leads.tasks.enriquecer_instagram"
    assert "apps.leads.tasks.enriquecer_instagram" in app.tasks  # /ig la encola por nombre
    assert "apps.leads.tasks.resumen_instagram" in app.tasks


def test_tarea_devuelve_el_resultado_y_libera_el_lock(enriquecidos):
    r = tasks.enriquecer_instagram(7, usuario="x", forzar=True)
    assert r["estado"] == "confirmado" and r["lead_id"] == 7
    assert enriquecidos == [(7, "x", True)]
    assert cache.get(tasks.IG_LOCK_KEY.format(lead_id=7)) is None


@pytest.mark.parametrize(
    "error, estado",
    [
        (BudgetExceeded("sin plata"), "sin_presupuesto"),
        (InstagramNotConfigured("falta"), "no_configurado"),
        (GoogleSearchNotConfigured("falta"), "no_configurado"),
        (InstagramError("Apify respondió 500"), "error"),
        (SoftTimeLimitExceeded(), "error"),
        (RuntimeError("raro"), "error"),
    ],
)
def test_un_error_no_sube_y_queda_contado(monkeypatch, error, estado):
    monkeypatch.setattr(ig_enriquecer, "enriquecer", lambda *a, **k: (_ for _ in ()).throw(error))
    lead_ = lead()
    r = tasks.enriquecer_instagram(lead_.pk)
    assert (r["estado"], r["nombre"]) == (estado, "Panadería La Espiga")
    assert cache.get(tasks.IG_LOCK_KEY.format(lead_id=lead_.pk)) is None


def test_el_lock_evita_dos_a_la_vez(enriquecidos):
    cache.add(tasks.IG_LOCK_KEY.format(lead_id=7), 1, 60)
    assert tasks.enriquecer_instagram(7)["estado"] == "en_curso"
    assert enriquecidos == []


def test_en_una_corrida_guarda_el_resultado_para_el_resumen(enriquecidos):
    tasks.enriquecer_instagram(7, corrida="abc")
    assert cache.get(tasks.IG_CORRIDA_KEY.format(corrida="abc", lead_id=7))["estado"] == "confirmado"


def test_avisar_manda_el_resultado_con_el_link_al_panel(enriquecidos, entorno):
    tasks.enriquecer_instagram(7, avisar=True)
    texto = entorno.last.text
    assert "✅ @laespiga.mj" in texto and "https://panel.ejemplo.com/panel/leads/7/" in texto


def test_sin_avisar_no_manda_nada(enriquecidos, entorno):
    tasks.enriquecer_instagram(7)
    assert entorno.sent == []


@pytest.mark.parametrize(
    "resultado, esperado",
    [
        ({"estado": "confirmado", "usuario": "la_espiga", "web_nueva": "https://laespiga.com.ar/"}, ["✅ @la\\_espiga", "laespiga.com.ar"]),
        ({"estado": "confirmado", "usuario": "cerrada", "privada": True}, ["privada"]),
        ({"estado": "dudoso", "usuario": "laespiga.oficial"}, ["🤔 @laespiga.oficial", "panel"]),
        ({"estado": "no_encontrado"}, ["No encontré el Instagram de Lead 7", "/ig 7 @usuario"]),
        ({"estado": "sin_presupuesto"}, ["Sin presupuesto de Apify"]),
        ({"estado": "no_configurado"}, ["APIFY_TOKEN"]),
        ({"estado": "en_curso"}, ["Ya estoy buscando"]),
        ({"estado": "no_existe"}, ["No existe el lead #7"]),
        ({"estado": "error"}, ["No pude buscar el Instagram de Lead 7"]),
    ],
)
def test_texto_del_resultado(resultado, esperado):
    texto = tasks.texto_instagram({"lead_id": 7, "nombre": "Lead 7", **resultado})
    for parte in esperado:
        assert parte in texto


# --- resumen de la corrida ---------------------------------------------------------------------


@freeze_time("2026-10-29 15:00:00")
def test_resumen_cuenta_por_estado_y_suma_lo_que_gasto_apify(entorno, settings):
    settings.APIFY_TOPE_MENSUAL_USD = 5
    inicio = timezone.now()
    ApiCost.objects.create(proveedor="apify", concepto="maps_search", usd=Decimal("1"), fecha=inicio - timedelta(days=2))
    costs.track("apify", "maps_search", "0.357")
    costs.track("apify", "google_search", "0.0055")
    costs.track("apify", "instagram_profile", "0.003")
    costs.track("anthropic:haiku", "score_leads", "0.2")
    estados = ["confirmado", "confirmado", "dudoso", "no_encontrado", "error", "sin_presupuesto", "salteado"]
    for i, estado in enumerate(estados, start=1):
        cache.set(tasks.IG_CORRIDA_KEY.format(corrida="c1", lead_id=i), {"lead_id": i, "estado": estado}, 60)
    resumen = tasks.resumen_instagram(list(range(1, 9)), "c1", inicio.isoformat())  # el 8 se perdió
    assert (resumen["confirmado"], resumen["dudoso"], resumen["no_encontrado"]) == (2, 1, 1)
    assert (resumen["errores"], resumen["sin_presupuesto"], resumen["salteado"]) == (2, 1, 1)
    texto = entorno.last.text
    assert "📸 Instagram de la prospección (8 leads)" in texto
    assert "✅ Confirmados: 2" in texto and "🤔 Dudosos: 1" in texto and "❌ No encontrados: 1" in texto
    assert "⚠️ Errores: 2" in texto and "💸 Sin presupuesto: 1" in texto
    assert "USD 0,37 (Maps 0,36 + Instagram 0,01)" in texto
    assert "mes: USD 1,37 de 5,00" in texto


def test_resumen_sin_token(entorno):
    for i in (1, 2):
        cache.set(tasks.IG_CORRIDA_KEY.format(corrida="c2", lead_id=i), {"lead_id": i, "estado": "no_configurado"}, 60)
    tasks.resumen_instagram([1, 2], "c2", timezone.now().isoformat())
    assert "APIFY_TOKEN" in entorno.last.text


# --- enganche con la prospección semanal -------------------------------------------------------


@pytest.fixture
def corrida(monkeypatch):
    """`run_prospection` falso que "toca" los leads de `tocados`."""
    estado = {"tocados": []}

    def falso(**kw):
        return {**tasks._empty_summary(), "fuente": "apify", "busquedas": 1, "busquedas_total": 1,
                "leads_nuevos": len(estado["tocados"]), "tocados": list(estado["tocados"])}

    monkeypatch.setattr(tasks, "run_prospection", falso)
    return estado


def test_la_prospeccion_busca_el_instagram_de_los_leads_tocados(corrida, enriquecidos, entorno):
    a, b = lead("A"), lead("B")
    descartado = lead("C", status="descartado")
    ya = lead("D", instagram_perfil={"actualizado": "2026-10-01T00:00:00+00:00"})
    corrida["tocados"] = [b.pk, a.pk, descartado.pk, ya.pk]
    summary = tasks.prospect_weekly()
    assert "tocados" not in summary
    assert [i for i, _, _ in enriquecidos] == [a.pk, b.pk]
    primero, segundo = (m.text for m in entorno.sent)
    assert "📸 Instagram: lo busco en 2 leads" in primero
    assert segundo.startswith("📸 Instagram de la prospección (2 leads)") and "✅ Confirmados: 2" in segundo


def test_sin_token_no_busca_y_lo_dice(corrida, enriquecidos, entorno, settings):
    settings.APIFY_TOKEN = ""
    corrida["tocados"] = [lead().pk]
    tasks.prospect_weekly()
    assert enriquecidos == []
    assert len(entorno.sent) == 1 and "falta APIFY_TOKEN" in entorno.last.text


def test_apagado_no_busca(corrida, enriquecidos, entorno, settings):
    settings.IG_AUTO_ACTIVO = False
    corrida["tocados"] = [lead().pk]
    tasks.prospect_weekly()
    assert enriquecidos == [] and len(entorno.sent) == 1 and "Instagram" not in entorno.last.text


def test_sin_leads_tocados_no_dice_nada_de_instagram(corrida, enriquecidos, entorno):
    tasks.prospect_weekly()
    assert enriquecidos == [] and "Instagram" not in entorno.last.text


def test_si_no_se_puede_encolar_avisa(corrida, enriquecidos, entorno, monkeypatch):
    def roto(*a, **k):
        raise OSError("redis caído")

    monkeypatch.setattr(tasks, "_encadenar", roto)
    corrida["tocados"] = [lead().pk]
    tasks.prospect_weekly()
    assert "No pude encolar la búsqueda de Instagram" in entorno.last.text
