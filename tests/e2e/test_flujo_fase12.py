"""Integración de Fase 12 (12.Q): el agente de marketing, de la idea a la pieza aprobada.

Piezas reales: vistas del panel, tareas Celery (eager), `pipeline`, `estrategia`, `cargar_catalogo`,
`core.costs` y `validar_guion`. Fakes (registry): LLM, renderer y notifier. Cero red, cero APIs pagas.
"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client
from django.urls import reverse

from apps.estudio.models import PiezaContenido
from apps.marketing import estrategia
from apps.marketing.models import RenderPieza
from apps.marketing.tasks import proponer_ideas_semanales
from core import costs
from core.contracts import registry
from core.contracts.fakes import FakeLLMClient, FakeNotifier, FakePiezaRenderer, minimal_guion

EJEMPLOS = Path(__file__).resolve().parents[2] / "apps" / "marketing" / "remotion" / "ejemplos"
R = RenderPieza.Estado

pytestmark = pytest.mark.django_db


def ejemplo(nombre: str) -> dict:
    return json.loads((EJEMPLOS / f"{nombre}.json").read_text(encoding="utf-8"))


class RendererConStickers(FakePiezaRenderer):
    """Como el servicio real: las historias dejan además `stickers.txt` junto a los PNG."""

    def render(self, guion, destino):
        rutas = super().render(guion, destino)
        if guion.get("formato") == "historia":
            (self._root() / destino / "stickers.txt").write_text("01: sticker\n", encoding="utf-8")
            rutas.append(f"{destino.strip('/')}/stickers.txt")
        return rutas


@pytest.fixture
def mkt(settings, tmp_path):
    """Marketing prendido, medios en un tmp y LLM/renderer/notifier fakes en el registry."""
    settings.MARKETING_ACTIVO = True
    settings.MARKETING_TOPE_MENSUAL_USD = 3
    settings.MARKETING_IDEAS_POR_SEMANA = 5
    settings.MEDIA_ROOT = tmp_path / "media"
    cache.clear()
    llm, renderer, notifier = FakeLLMClient(), RendererConStickers(), FakeNotifier()
    with registry.override("llm_client", llm), registry.override("pieza_renderer", renderer), registry.override(
        "notifier", notifier
    ):
        yield type("Mkt", (), {"llm": llm, "renderer": renderer, "notifier": notifier})
    cache.clear()


@pytest.fixture
def panel(db):
    c = Client()
    c.force_login(get_user_model().objects.create_user("ulises", password="x", is_staff=True))
    return c


def idea(texto="Carrusel: respondés lo mismo todos los días", **kw) -> PiezaContenido:
    datos = dict(estado="idea", formato="carrusel", pilar="demostracion", objetivo="utilidad", tema="repeticion")
    datos.update(kw)
    return PiezaContenido.objects.create(idea=texto, **datos)


def generar(panel, p):
    r = panel.post(reverse("panel:pieza_generar", args=[p.pk]))
    assert r.status_code == 302
    return RenderPieza.objects.filter(pieza=p).order_by("-version").first()


def ficha(panel, p) -> str:
    r = panel.get(reverse("panel:pieza_detalle", args=[p.pk]))
    assert r.status_code == 200
    return r.content.decode()


# --- carrusel: idea -> generar -> borrador -> aprobar / rechazar -> rehacer -----------------------


def test_carrusel_de_la_idea_a_la_pieza_aprobada(mkt, panel):
    mkt.llm.guiones = [ejemplo("carrusel-senales-web")]
    mkt.llm.guion_usd = 0.2
    p = idea()
    assert 'data-accion="generar"' in ficha(panel, p)

    r = generar(panel, p)
    p.refresh_from_db()
    n = len(ejemplo("carrusel-senales-web")["escenas"])
    assert r.estado == R.LISTO and r.version == 1 and r.archivos == [f"marketing/{p.pk}/1/{i:02d}.png" for i in range(1, n + 1)]
    assert p.estado == "borrador"
    assert mkt.llm.calls[0][0] == "generate_guion" and mkt.llm.calls[0][1]["feedback"] is None
    assert mkt.renderer.calls[0][1] == f"marketing/{p.pk}/1"
    assert any("Pieza lista" in m.text for m in mkt.notifier.sent)
    html = ficha(panel, p)
    assert html.count('class="placa"') == n and "Rehacer" in html

    assert panel.get(reverse("panel:pieza_archivo", args=[p.pk, 1, "01.png"])).status_code == 200
    assert panel.get(reverse("panel:pieza_descargar", args=[p.pk, 1])).status_code == 200

    assert panel.post(reverse("panel:render_aprobar", args=[r.pk])).status_code == 302
    r.refresh_from_db()
    p.refresh_from_db()
    assert r.estado == R.APROBADO and p.estado == "borrador"  # nada se publica solo


def test_rechazar_vuelve_a_idea_y_rehacer_manda_el_feedback(mkt, panel):
    mkt.llm.guiones = [ejemplo("carrusel-senales-web")]
    p = idea()
    r1 = generar(panel, p)
    panel.post(reverse("panel:render_rechazar", args=[r1.pk]), {"motivo": "muy largo el gancho"})
    r1.refresh_from_db()
    p.refresh_from_db()
    assert r1.estado == R.RECHAZADO and r1.motivo_rechazo == "muy largo el gancho" and p.estado == "idea"

    r2 = generar(panel, p)
    p.refresh_from_db()
    assert r2.version == 2 and r2.estado == R.LISTO and p.estado == "borrador"
    assert mkt.llm.calls[1][1]["feedback"] == "muy largo el gancho"


def test_rechazar_sin_motivo_no_cambia_nada(mkt, panel):
    mkt.llm.guiones = [ejemplo("carrusel-senales-web")]
    p = idea()
    r = generar(panel, p)
    panel.post(reverse("panel:render_rechazar", args=[r.pk]), {"motivo": "  "})
    r.refresh_from_db()
    assert r.estado == R.LISTO


# --- historia: PNG + stickers.txt -------------------------------------------------------------


def test_historia_lista_los_png_y_el_stickers_txt(mkt, panel):
    guion = ejemplo("historia-repetis-tareas")
    mkt.llm.guiones = [guion]
    p = idea("Historia: ¿repetís tareas?", formato="historia", tema="tareas")
    r = generar(panel, p)
    n = len(guion["escenas"])
    assert r.estado == R.LISTO
    assert [Path(a).name for a in r.archivos] == [f"{i:02d}.png" for i in range(1, n + 1)] + ["stickers.txt"]
    html = ficha(panel, p)
    assert html.count('class="placa"') == n
    z = zipfile.ZipFile(io.BytesIO(panel.get(reverse("panel:pieza_descargar", args=[p.pk, 1])).content))
    assert "stickers.txt" in z.namelist() and "01.png" in z.namelist()


# --- tope, presupuesto, apagado, guion inválido ------------------------------------------------


def test_tope_mensual_falla_sin_llamar_al_llm(mkt, panel):
    costs.track("anthropic:sonnet", "marketing_guion", 3)
    p = idea()
    r = generar(panel, p)
    p.refresh_from_db()
    assert r.estado == R.FALLIDO and "Tope mensual" in r.error and p.estado == "idea"
    assert mkt.llm.calls == [] and mkt.renderer.calls == []
    assert any("Tope mensual" in m.text for m in mkt.notifier.sent)


def test_budget_exceeded_deja_fallido_y_la_pieza_igual(mkt, panel):
    mkt.llm.guion_budget_exceeded = True
    p = idea()
    r = generar(panel, p)
    p.refresh_from_db()
    assert r.estado == R.FALLIDO and "presupuesto" in r.error.lower()
    assert p.estado == "idea" and mkt.renderer.calls == []


def test_guion_invalido_deja_fallido_sin_renderizar(mkt, panel):
    malo = minimal_guion()
    malo["escenas"] = malo["escenas"][:1]
    mkt.llm.guiones = [malo]
    p = idea(formato="carrusel")
    r = generar(panel, p)
    p.refresh_from_db()
    assert r.estado == R.FALLIDO and "Guion inválido" in r.error
    assert mkt.renderer.calls == [] and p.estado == "idea"


def test_marketing_apagado_no_muestra_ni_hace_nada(mkt, panel, settings):
    settings.MARKETING_ACTIVO = False
    p = idea()
    assert 'data-accion="generar"' not in ficha(panel, p)
    assert panel.post(reverse("panel:pieza_generar", args=[p.pk])).status_code == 403
    assert panel.post(reverse("panel:estrategia_ideas")).status_code == 403
    assert proponer_ideas_semanales.delay().get() is None
    assert RenderPieza.objects.count() == 0 and mkt.llm.calls == [] and mkt.notifier.sent == []


# --- catálogo -> métricas a mano -> ideas semanales -------------------------------------------


def cargar_metricas(panel, p, **valores):
    datos = {c: "" for c in PiezaContenido.METRICAS}
    datos.update({k: str(v) for k, v in valores.items()}, tema=p.tema)
    r = panel.post(reverse("panel:pieza_metricas", args=[p.pk]), datos)
    assert r.status_code == 302
    p.refresh_from_db()


def mk(texto, tema, **kw):
    d = dict(idea=texto, pilar="educacion", formato="carrusel", objetivo="utilidad", tema=tema, por_que="cubre un hueco")
    d.update(kw)
    return d


def test_catalogo_metricas_e_ideas_semanales_sin_repetir(mkt, panel):
    call_command("cargar_catalogo")
    assert PiezaContenido.objects.count() == 36
    assert set(PiezaContenido.objects.values_list("estado", flat=True)) == {"programado"}
    call_command("cargar_catalogo")  # idempotente
    assert PiezaContenido.objects.count() == 36

    # Métricas a mano por el formulario del panel.
    primera = PiezaContenido.objects.exclude(fecha=None).order_by("fecha", "id").first()
    cargar_metricas(panel, primera, likes=40, guardados=10, alcance=900)
    assert primera.metricas_actualizadas is not None and primera.puntaje() is not None
    assert estrategia.mix(5) == {"explotar": 0, "explorar": 5}  # sin 8 semanas de datos: mix balanceado

    # Las dos últimas piezas por fecha comparten tema; la última lleva métricas 8+ semanas después.
    ultimas = list(PiezaContenido.objects.exclude(fecha=None).order_by("-fecha", "-id")[:2])
    ids_ultimas = [u.pk for u in ultimas]
    PiezaContenido.objects.filter(pk__in=ids_ultimas).update(tema="automatizacion")
    PiezaContenido.objects.filter(pk=primera.pk).update(fecha="2026-09-01")
    cargar_metricas(panel, PiezaContenido.objects.get(pk=ids_ultimas[0]), likes=80, comentarios=5, consultas=2)
    assert estrategia.datos_suficientes() is True and estrategia.mix(5) == {"explotar": 3, "explorar": 2}

    existente = PiezaContenido.objects.exclude(pk__in=ids_ultimas).exclude(tema="").first()
    mkt.llm.ideas = [
        mk(existente.idea, "otro-tema", por_que="repite una pieza"),  # duplicada del catálogo
        mk("Cómo ordenar los pedidos de un local de comida", "automatizacion", por_que="mismo tema 3 veces"),
        mk("Qué mirar antes de pagar un sistema de turnos", "turnos", por_que="explotar: guardados altos"),
        mk("Tres preguntas para saber si tu web vende", "web que vende", formato="carrusel", por_que="explorar: tema nuevo"),
        mk("Detrás de escena: cómo armamos un presupuesto", "presupuesto", pilar="persona", por_que="explorar: pilar poco usado"),
    ]
    antes = PiezaContenido.objects.count()
    ids = proponer_ideas_semanales.delay().get()

    # Con datos, el mix se aplica en código: las 3 ideas válidas caen en un mismo grupo y el tope
    # de ese grupo (explorar = 2) deja pasar solo las dos primeras.
    assert len(ids) == 2 and PiezaContenido.objects.count() == antes + 2
    nuevas = PiezaContenido.objects.filter(pk__in=ids)
    assert {n.estado for n in nuevas} == {"idea"} and {n.semana for n in nuevas} == {"banco"}
    assert all(n.texto.startswith("Por qué:") for n in nuevas)
    assert {n.tema for n in nuevas} == {"turnos", "web que vende"}

    ctx = mkt.llm.calls[0][1]["contexto"]
    assert ctx["mix"] == {"explotar": 3, "explorar": 2}
    assert len(ctx["piezas_existentes"]) == antes and ctx["temas_recientes"][:2] == ["automatizacion"] * 2
    assert mkt.llm.calls[0][1]["cantidad"] == 5
    assert any("idea(s) nueva(s)" in m.text for m in mkt.notifier.sent)
    assert "Por qué: " in ficha(panel, nuevas.first())
