"""Tanda semanal de ideas (S5)."""

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.estudio.models import PiezaContenido as P
from apps.marketing.tasks import proponer_ideas_semanales
from core.contracts.ideas import FORMATOS, OBJETIVOS, PILARES

from .conftest import crear_pieza

pytestmark = pytest.mark.django_db


def mk(texto, tema, **kw):
    d = dict(idea=texto, pilar="educacion", formato="carrusel", objetivo="utilidad", tema=tema, por_que="cubre un hueco")
    d.update(kw)
    return d


def correr():
    return proponer_ideas_semanales.delay().get()


def test_inactivo_no_hace_nada(settings, llm, notifier):
    settings.MARKETING_ACTIVO = False
    assert correr() is None
    assert llm.calls == [] and notifier.sent == [] and P.objects.count() == 0


def test_crea_ideas_en_el_banco_y_avisa(activo, llm, notifier):
    llm.ideas = [
        mk("Cómo medir cuánto tardás en responder consultas", "tiempos", por_que="explorar: tema nuevo"),
        mk("Qué datos pedir antes de hacer una tienda online", "tienda", formato="carrusel", pilar="confianza"),
    ]
    llm.ideas_usd = 0.0123
    ids = correr()
    assert len(ids) == 2
    a, b = P.objects.order_by("id")
    assert (a.estado, a.semana, a.fecha) == ("idea", "banco", None)
    assert (a.idea, a.pilar, a.formato, a.objetivo, a.tema) == (
        "Cómo medir cuánto tardás en responder consultas", "educacion", "carrusel", "utilidad", "tiempos")
    assert "explorar: tema nuevo" in a.texto  # el por_que va en `texto`
    assert (b.formato, b.pilar) == ("carrusel", "confianza")
    assert len(notifier.sent) == 1
    txt = notifier.sent[0].text
    assert "Cómo medir" in txt and "Qué datos pedir" in txt and "0.01" in txt


def test_pide_la_cantidad_configurada_con_el_contexto_de_estrategia(activo, llm, notifier):
    activo.MARKETING_IDEAS_POR_SEMANA = 4
    crear_pieza("Pieza ya subida", tema="hecho", formato="carrusel", estado="publicado", fecha="2026-01-01")
    correr()
    llamada = llm.calls[0][1]
    assert llamada["cantidad"] == 4
    ctx = llamada["contexto"]
    assert ctx["piezas_existentes"] == [{"idea": "Pieza ya subida", "tema": "hecho", "formato": "carrusel"}]
    assert ctx["temas_recientes"] == ["hecho"]
    assert ctx["mix"] == {"explotar": 0, "explorar": 4}
    assert ctx["ranking"] == {"pilar": {}, "formato": {}, "objetivo": {}}
    assert ctx["valores_permitidos"] == {
        "pilar": list(PILARES), "formato": list(FORMATOS), "objetivo": list(OBJETIVOS)}
    assert set(ctx["menos_usados"]) == {"pilares", "formatos"}


def test_solo_crea_las_ideas_que_pasan_el_filtro(activo, llm, notifier):
    crear_pieza("Tres señales de que tu web necesita un rediseño", tema="rediseno", estado="programado")
    llm.ideas = [
        mk("3 señales de que tu web necesita un rediseño", "rediseno-b"),  # repetida
        mk("Qué automatizar primero en un local gastronómico", "gastro"),  # ok
        {"idea": "rota"},  # inválida
        mk("Qué automatizar primero en un local gastronómico hoy", "gastro-2"),  # repetida del lote
    ]
    ids = correr()
    assert len(ids) == 1
    assert P.objects.filter(semana="banco").get().idea == "Qué automatizar primero en un local gastronómico"
    assert "descart" in notifier.sent[0].text


def test_sin_presupuesto_avisa_y_no_crea(activo, llm, notifier):
    llm.ideas_budget_exceeded = True
    assert correr() == []
    assert P.objects.count() == 0
    assert len(notifier.sent) == 1 and "presupuesto" in notifier.sent[0].text.lower()


def test_todas_descartadas_avisa(activo, llm, notifier):
    crear_pieza("Cómo medir cuánto tardás en responder consultas", tema="tiempos")
    llm.ideas = [mk("Cómo medir cuánto tardás en responder consultas", "tiempos")]
    assert correr() == []
    assert len(notifier.sent) == 1 and "ninguna" in notifier.sent[0].text.lower()


def test_comando_proponer_ideas(activo, llm, notifier, capsys):
    llm.ideas = [
        mk("Cómo medir cuánto tardás en responder consultas", "tiempos"),
        mk("Qué datos pedir antes de hacer una tienda online", "tienda"),
    ]
    call_command("proponer_ideas")
    assert P.objects.filter(semana="banco").count() == 2
    assert "Ideas nuevas en el banco: 2" in capsys.readouterr().out


def test_comando_inactivo(settings, llm, notifier):
    settings.MARKETING_ACTIVO = False
    with pytest.raises(CommandError):
        call_command("proponer_ideas")


def test_texto_del_aviso_escapa_markdown(activo, llm, notifier):
    llm.ideas = [mk("Idea con _guiones_ y *estrellas* para probar", "esc")]
    correr()
    assert "\\_guiones\\_" in notifier.sent[0].text
