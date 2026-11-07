"""T9 (L8): el agente solo trabaja con carrusel e historia; los reels (hechos a mano) no cuentan."""

import io
import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from django.core.management import call_command

from apps.estudio.models import PiezaContenido as P
from apps.marketing import contexto, estrategia, pipeline
from apps.marketing.models import RenderPieza
from apps.marketing.tasks import generar_pieza
from core import costs
from core.contracts.ideas import FORMATOS, validar_idea
from core.contracts.fakes import minimal_ideas

from .conftest import crear_pieza

pytestmark = pytest.mark.django_db
DIR = Path(__file__).resolve().parents[1] / "catalogo"


def idea(texto, tema="tema", **kw):
    d = dict(idea=texto, pilar="educacion", formato="carrusel", objetivo="utilidad", tema=tema, por_que="porque")
    d.update(kw)
    return d


def publicada(dia, **kw):
    datos = dict(estado="publicado", fecha=dia, formato="carrusel", pilar="educacion", objetivo="utilidad", tema=f"t{dia}")
    datos.update(kw)
    return crear_pieza(f"idea {dia} {kw.get('formato', '')}", **datos)


# --- contrato -------------------------------------------------------------------------


def test_contrato_solo_carrusel_e_historia():
    assert FORMATOS == ("carrusel", "historia")
    assert validar_idea(idea("x", formato="reel")) == ["formato: valor no permitido (válidos: carrusel, historia)"]
    assert validar_idea(idea("x", formato="historia")) == []
    assert all(validar_idea(i) == [] for i in minimal_ideas(9))
    assert {i["formato"] for i in minimal_ideas(9)} <= {"carrusel", "historia"}


def test_valores_permitidos_del_contexto_sin_reel():
    assert pipeline.contexto_ideas(5)["valores_permitidos"]["formato"] == ["carrusel", "historia"]


# --- generar --------------------------------------------------------------------------


def test_generar_reel_falla_sin_gastar(activo, llm, renderer, notifier):
    p = crear_pieza(formato="reel")
    rid = generar_pieza.delay(p.id).get()
    r = RenderPieza.objects.get(pk=rid)
    assert r.estado == RenderPieza.Estado.FALLIDO and "formato no soportado" in r.error and "carrusel o historia" in r.error
    assert llm.calls == [] and renderer.calls == [] and costs.month_total_for(pipeline.CONCEPTO_GUION) == 0


# --- ideas ----------------------------------------------------------------------------


def test_filtrar_ideas_descarta_reel():
    reel, ok = idea("Cómo preparar fotos de productos", tema="fotos", formato="reel"), idea("Qué automatizar primero", tema="auto")
    aceptadas, descartadas = estrategia.filtrar_ideas([reel, ok], cantidad=5)
    assert aceptadas == [ok]
    assert descartadas == [(reel, "formato reel: el agente no propone reels")]


def test_tanda_semanal_no_crea_reels(activo, llm, notifier):
    llm.ideas = [idea("Cómo medir cuánto tardás en responder", tema="a", formato="reel"), idea("Un bot para turnos", tema="b")]
    ids = pipeline.proponer_ideas_semana()
    assert [P.objects.get(pk=i).formato for i in ids] == ["carrusel"]


# --- los reels no cuentan -------------------------------------------------------------


def test_piezas_existentes_excluye_reels():
    crear_pieza("Un carrusel", tema="uno")
    crear_pieza("Un reel a mano", tema="dos", formato="reel")
    assert [p["idea"] for p in contexto.piezas_existentes()] == ["Un carrusel"]


def test_similitud_ignora_reels():
    reel = crear_pieza("Tres señales de que tu web necesita un rediseño", tema="rediseno", formato="reel")
    aceptadas, _ = estrategia.filtrar_ideas([idea(reel.idea, tema="rediseno")], cantidad=5)
    assert len(aceptadas) == 1
    nueva = crear_pieza("Tres señales de que tu web necesita un rediseño", tema="rediseno")
    assert estrategia.parecidas(nueva) == []
    assert pipeline._guion_repetido({"escenas": [{"componente": "portada", "titulo": reel.idea}]}, nueva) is None


def test_ranking_y_datos_suficientes_ignoran_reels():
    publicada(date(2026, 1, 5), likes=10)
    publicada(date(2026, 1, 6), formato="reel", likes=100000)
    publicada(date(2026, 4, 6), formato="reel", likes=1)  # abarcaría 8+ semanas, pero no cuenta
    r = estrategia.ranking()
    assert "reel" not in r["formato"] and r["formato"]["carrusel"]["cantidad"] == 1
    assert r["pilar"]["educacion"] == {"promedio": 10.0, "cantidad": 1}
    assert not estrategia.datos_suficientes()


def test_menos_usados_ignora_reels():
    for n in range(3):
        crear_pieza(f"r{n}", formato="reel", pilar="persona")
    m = estrategia.menos_usados()
    assert "reel" not in m["formatos"] and m["pilares"][0] == "educacion"


def test_temas_recientes_y_regla_consecutiva_ignoran_reels():
    publicada(date(2026, 1, 1), tema="web")
    publicada(date(2026, 1, 2), tema="bot")
    publicada(date(2026, 1, 3), formato="reel", tema="bot")
    publicada(date(2026, 1, 4), formato="reel", tema="bot")
    assert estrategia.temas_recientes() == ["bot", "web"]
    aceptadas, descartadas = estrategia.filtrar_ideas([idea("Un bot que responde horarios y precios", tema="bot")], cantidad=5)
    assert len(aceptadas) == 1 and not descartadas


# --- catálogo -------------------------------------------------------------------------


def test_catalogo_sin_reels_carga_36():
    for n in ("plan_nov_dic_2026.json", "redes_30_dias.json"):
        assert all(e["formato"] != "reel" for e in json.loads((DIR / n).read_text(encoding="utf-8")))
    out = io.StringIO()
    call_command("cargar_catalogo", stdout=out)
    assert P.objects.count() == 36 and "36 creadas" in out.getvalue()


def test_cargar_catalogo_omite_entradas_reel(tmp_path):
    base = json.loads((DIR / "redes_30_dias.json").read_text(encoding="utf-8"))[0]
    archivo = tmp_path / "c.json"
    archivo.write_text(json.dumps([base, {**base, "clave": "x-reel", "formato": "reel"}]), encoding="utf-8")
    out = io.StringIO()
    call_command("cargar_catalogo", archivo=[str(archivo)], stdout=out)
    assert list(P.objects.values_list("clave_catalogo", flat=True)) == [base["clave"]]
    assert "1 omitidas" in out.getvalue()
