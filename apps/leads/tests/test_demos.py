from __future__ import annotations

from decimal import Decimal

import pytest

from apps.leads import demos
from apps.leads.models import Interaction, Lead
from apps.llm import dossier as dz
from core import costs
from core.contracts.fakes import FakeNotifier
from core.contracts.ports import BudgetExceeded


def dossier(necesidad="landing", **extra):
    return {"resumen": "Mueblería con catálogo en Instagram.", "necesidad": necesidad, "por_que": "Compara antes.",
            "dolores": [{"texto": "Sin web", "fuente": "su web"}], "objeciones": [], "apertura": "Vi tus muebles.",
            "datos_para_demo": {}, "fuentes": ["https://a.com"], "busquedas": 2, "usd": 0.05, **extra}


PLAN = {"gancho": "Vi que en Maps te piden el catálogo con precios.", "guion": "Hola, soy Ulises, de acá.",
        "cuando_ir": "martes a media tarde", "preguntas": ["¿Cómo te llegan las consultas?"]}


class FakeLLM:
    """Solo `investigar_lead`: si el código intentara armar una demo, fallaría con AttributeError."""

    def __init__(self, necesidad="landing", *, dossier_error=None, plan=None):
        self.necesidad, self.dossier_error, self.plan = necesidad, dossier_error, plan
        self.calls: list[tuple] = []

    def investigar_lead(self, lead, *, max_busquedas):
        self.calls.append(("dossier", lead["nombre"], max_busquedas))
        if self.dossier_error:
            raise self.dossier_error
        return dossier(self.necesidad, **({"abordaje": self.plan} if self.plan else {}))


@pytest.fixture(autouse=True)
def _cache_limpio():
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.DEMOS_TOPE_MENSUAL_USD = 2
    return tmp_path


def lead(db, nombre="Mueblería Roble", score=85, status="sugerido", **extra):
    return Lead.objects.create(nombre=nombre, score=score, status=status, rubro="mueblería",
                               localidad="Marcos Juárez, Córdoba", telefono="03472 123456", **extra)


def test_candidatos_los_mejores_sin_dossier(db, settings):
    settings.DEMOS_SCORE_MIN = 70
    a = lead(db, "A", 90)
    b = lead(db, "B", 80, status="contactar")
    lead(db, "C", 95, dossier={"resumen": "ya"})
    lead(db, "D", 60)
    lead(db, "E", 99, status="descartado")
    lead(db, "F", 75)
    assert [l.pk for l in demos.candidatos(2)] == [a.pk, b.pk]


@pytest.mark.parametrize("necesidad", ["landing", "bot_whatsapp", "ecommerce", "ninguno"])
def test_procesar_solo_arma_el_dossier(db, media, necesidad):
    l = lead(db)
    llm = FakeLLM(necesidad)
    demos.procesar(l, llm)
    l.refresh_from_db()
    assert l.dossier["necesidad"] == necesidad and l.demo == {}
    assert [c[0] for c in llm.calls] == ["dossier"]
    assert not (media / "demos").exists()
    assert Interaction.objects.filter(lead=l, text__startswith="Dossier:").exists()


def test_procesar_no_repite_si_ya_tiene_dossier(db):
    l = lead(db, dossier=dossier())
    llm = FakeLLM()
    demos.procesar(l, llm)
    assert llm.calls == []


def test_aviso_lleva_al_plan_de_la_visita(db):
    l = lead(db, dossier=dossier("ecommerce"))
    texto = demos.aviso(l)
    assert "Tienda online" in texto and "plan para la visita" in texto and "Vi tus muebles." in texto
    l.dossier = dossier("ninguno", abordaje=PLAN)
    texto = demos.aviso(l)
    assert "plan para la visita" in texto and PLAN["gancho"] in texto and "Cuándo ir: martes" in texto
    assert "Vi tus muebles." not in texto


def test_dossier_invalido_queda_marcado(db):
    l = lead(db)
    llm = FakeLLM(dossier_error=dz.DossierInvalido("sin <dossier>"))
    demos.procesar(l, llm)
    assert "error" in l.dossier and l.demo == {}
    assert demos.candidatos() == []  # no se vuelve a intentar sola
    assert "No se pudo armar el dossier" in demos.aviso(l)


def test_correr_semana_respeta_cantidad_y_avisa(db, settings):
    settings.DEMOS_POR_SEMANA = 2
    for i in range(3):
        lead(db, f"L{i}", 90 - i)
    notifier = FakeNotifier()
    out = demos.correr_semana(llm=FakeLLM(), notifier=notifier)
    assert len(out["procesados"]) == 2 and out["cortado"] is None
    assert len(notifier.sent) == 2 and not any(m.media or m.buttons for m in notifier.sent)


def test_correr_semana_corta_por_el_tope(db, settings):
    settings.DEMOS_TOPE_MENSUAL_USD = 1
    costs.track("anthropic:haiku", "dossier_lead", Decimal("0.9"))
    lead(db)
    out = demos.correr_semana(llm=FakeLLM(), notifier=FakeNotifier())
    assert out["cortado"] == "tope_demos" and out["procesados"] == []


def test_correr_semana_corta_sin_presupuesto_general(db):
    lead(db)
    out = demos.correr_semana(llm=FakeLLM(dossier_error=BudgetExceeded("no")), notifier=FakeNotifier())
    assert out["cortado"] == "presupuesto"


def test_correr_semana_apagado(db, settings):
    settings.DEMOS_ACTIVO = False
    lead(db)
    assert demos.correr_semana(llm=FakeLLM())["cortado"] == "apagado"


# --- Plan de visita a pedido ---------------------------------------------------------


def test_procesar_forzado_rehace_y_anota_el_gancho(db):
    l = lead(db, dossier=dossier())
    demos.procesar(l, FakeLLM(plan=PLAN), forzar=True)
    l.refresh_from_db()
    assert demos.tiene_abordaje(l) and l.dossier["abordaje"]["gancho"] == PLAN["gancho"]
    assert Interaction.objects.filter(lead=l, text__contains="Gancho: Vi que en Maps").exists()


def test_rehacer_que_falla_conserva_el_dossier_anterior(db):
    l = lead(db, dossier=dossier(abordaje=PLAN))
    demos.procesar(l, FakeLLM(dossier_error=dz.DossierInvalido("roto")), forzar=True)
    l.refresh_from_db()
    assert "error" not in l.dossier and l.dossier["abordaje_error"] == "roto" and demos.tiene_abordaje(l)


def test_preparar_corre_y_libera_el_candado(db):
    from django.core.cache import cache

    l = lead(db, score=20)  # sirve para cualquier lead, no solo los mejores
    cache.set(f"preparar_visita:{l.pk}", 1)
    assert demos.preparando(l)
    assert demos.preparar(l.pk, llm=FakeLLM(plan=PLAN)) == {"estado": "ok"}
    assert not demos.preparando(l)


def test_preparar_sin_presupuesto(db, settings):
    settings.DEMOS_TOPE_MENSUAL_USD = 0
    l = lead(db)
    assert demos.preparar(l.pk, llm=FakeLLM(plan=PLAN)) == {"estado": "sin_presupuesto"}
    assert demos.pedir_plan(l) == "sin_presupuesto"


def test_pedir_plan_no_encola_dos_veces(db, monkeypatch):
    from apps.leads import tasks

    llamadas = []
    monkeypatch.setattr(tasks.preparar_visita, "delay", lambda pk: llamadas.append(pk))
    l = lead(db)
    assert demos.pedir_plan(l) == "encolado"
    assert demos.pedir_plan(l) == "en_curso"
    assert llamadas == [l.pk] and demos.preparando(l)
