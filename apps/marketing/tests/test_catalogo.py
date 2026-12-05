import io
import json
from pathlib import Path

import pytest
from django.core.management import call_command

from apps.estudio.models import PiezaContenido as P

DIR = Path(__file__).resolve().parents[1] / "catalogo"
ARCHIVOS = ["plan_nov_dic_2026.json", "redes_30_dias.json"]
CLAVES = {"clave", "formato", "pilar", "objetivo", "tema", "idea", "texto", "cta", "es_demo", "fecha", "dia", "semana"}


def _datos(nombre):
    return json.loads((DIR / nombre).read_text(encoding="utf-8"))


def _total():
    return sum(len(_datos(n)) for n in ARCHIVOS)


def _cargar():
    out = io.StringIO()
    call_command("cargar_catalogo", stdout=out)
    return out.getvalue()


@pytest.mark.parametrize("nombre", ARCHIVOS)
def test_json_valido(nombre):
    entradas = _datos(nombre)
    assert entradas
    assert len({e["clave"] for e in entradas}) == len(entradas)
    for e in entradas:
        assert set(e) == CLAVES, e["clave"]
        assert e["formato"] in P.Formato.values
        assert e["pilar"] in P.Pilar.values
        assert e["objetivo"] in P.Objetivo.values
        assert e["semana"] in P.Semana.values and e["semana"] != "banco"
        assert isinstance(e["es_demo"], bool)
        assert e["idea"] and len(e["idea"]) <= 300
        assert e["texto"].strip()
        assert 0 < len(e["tema"]) <= 40
        assert len(e["cta"]) <= 300
        assert len(e["clave"]) <= 80


def test_conteos_y_fechas():
    plan, redes = (_datos(n) for n in ARCHIVOS)
    assert (len(plan), len(redes)) == (17, 19)
    assert all(e["fecha"] and e["dia"] is None for e in plan)
    assert min(e["fecha"] for e in plan) == "2026-11-09"
    assert max(e["fecha"] for e in plan) == "2026-12-05"
    assert all(e["fecha"] is None and 1 <= e["dia"] <= 30 for e in redes)
    assert {e["semana"] for e in redes} == {"s1", "s2", "s3", "s4"}


@pytest.mark.django_db
def test_crea_todas_las_piezas_programadas():
    salida = _cargar()
    assert P.objects.count() == _total() == 36
    assert P.objects.filter(estado="programado").count() == 36
    assert "36 creadas" in salida
    assert P.objects.get(clave_catalogo="redes-C2").semana == "s1"
    assert P.objects.get(clave_catalogo="redes-S5").semana == "s4"
    p = P.objects.get(clave_catalogo="plan-2026-11-17-carrusel-5-senales-web")
    assert str(p.fecha) == "2026-11-17" and p.formato == "carrusel" and p.semana == "s1"


@pytest.mark.django_db
def test_rerun_idempotente_y_preserva_metricas_y_estado():
    _cargar()
    p = P.objects.get(clave_catalogo="redes-C2")
    p.likes, p.alcance, p.estado = 7, 300, "publicado"
    p.tema, p.idea = "cambiado", "editada"
    p.save()
    salida = _cargar()
    assert P.objects.count() == 36
    assert "0 creadas, 1 actualizadas" in salida
    p.refresh_from_db()
    assert (p.likes, p.alcance, p.estado) == (7, 300, "publicado")
    original = next(e for e in _datos("redes_30_dias.json") if e["clave"] == "redes-C2")
    assert (p.idea, p.tema) == (original["idea"], original["tema"])
    assert "0 creadas, 0 actualizadas, 36 sin cambios" in _cargar()


@pytest.mark.django_db
def test_archivo_unico():
    call_command("cargar_catalogo", archivo=[str(DIR / "redes_30_dias.json")], stdout=io.StringIO())
    assert P.objects.count() == 19
