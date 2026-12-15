"""preparar.py: cada carrusel e historia del plan queda generado, con reintentos acotados."""

from datetime import date, time, timedelta

import pytest
from freezegun import freeze_time

from apps.estudio.models import PiezaContenido
from apps.marketing import preparar
from apps.marketing.models import RenderPieza, SlotPublicacion

from .conftest import crear_pieza, ejemplo

pytestmark = pytest.mark.django_db

R = RenderPieza.Estado
HOY = date(2026, 12, 15)  # martes


def slot(fecha, formato="carrusel", pieza=None, hora=time(19, 0)):
    lunes = fecha - timedelta(days=fecha.weekday())
    return SlotPublicacion.objects.create(semana=lunes, fecha=fecha, hora=hora, formato=formato, pieza=pieza)


@freeze_time("2026-12-15 10:00:00-03:00")
def test_genera_la_pieza_de_cada_lugar_sin_render(activo, llm, renderer, notifier):
    p1 = crear_pieza("Carrusel de mañana", fecha=HOY + timedelta(days=1))
    p2 = crear_pieza("Historia de hoy", formato="historia", fecha=HOY)
    slot(HOY + timedelta(days=1), pieza=p1)
    slot(HOY, "historia", pieza=p2)
    llm.guiones = [ejemplo("historia-repetis-tareas"), ejemplo("carrusel-senales-web")]

    res = preparar.preparar()

    assert len(res.listas) == 2 and not res.fallidas
    assert RenderPieza.objects.get(pieza=p1).estado == R.LISTO
    assert RenderPieza.objects.get(pieza=p2).estado == R.LISTO


@freeze_time("2026-12-15 10:00:00-03:00")
def test_no_toca_lo_que_ya_esta_listo_ni_lo_lejano_ni_los_reels_hablados(activo, llm, renderer, notifier):
    from apps.marketing.models import GuionReel

    lista = crear_pieza("Ya lista")
    RenderPieza.objects.create(pieza=lista, version=1, estado=R.LISTO)
    lejana = crear_pieza("Lejana")
    slot(HOY, pieza=lista)
    slot(HOY + timedelta(days=5), pieza=lejana)
    guion = GuionReel.objects.create(semana=date(2026, 12, 14), numero=1, titulo="Hablado", gancho="g", guion="x")
    hablado = slot(HOY, "reel")
    hablado.guion = guion
    hablado.save()

    res = preparar.preparar()

    assert res.listas == [] and llm.calls == []


@freeze_time("2026-12-15 10:00:00-03:00")
def test_reintenta_un_fallido_con_el_error_como_feedback(activo, llm, renderer, notifier):
    p = crear_pieza("Falló ayer")
    RenderPieza.objects.create(pieza=p, version=1, estado=R.FALLIDO, error="Guion inválido: titulo largo")
    slot(HOY + timedelta(days=1), pieza=p)

    res = preparar.preparar()

    assert len(res.listas) == 1
    feedback = llm.calls[0][1]["feedback"]
    assert "titulo largo" in feedback


@freeze_time("2026-12-15 10:00:00-03:00")
def test_tope_de_intentos_por_dia(activo, llm, renderer, notifier, settings):
    settings.PREPARAR_INTENTOS_DIA = 2
    renderer.fail = True
    p = crear_pieza("Siempre falla")
    slot(HOY + timedelta(days=1), pieza=p)

    preparar.preparar()
    preparar.preparar()
    res = preparar.preparar()  # tercera vez: ya no intenta

    assert RenderPieza.objects.filter(pieza=p, estado=R.FALLIDO).count() == 2
    assert res.listas == [] and len(res.fallidas) == 1
    assert "no pude dejar listas" in notifier.sent[-1].text


@freeze_time("2026-12-15 10:00:00-03:00")
def test_lugar_sin_pieza_toma_una_del_banco(activo, llm, renderer, notifier):
    banco = crear_pieza("Del banco", semana=PiezaContenido.Semana.BANCO)
    s = slot(HOY + timedelta(days=1))

    res = preparar.preparar()

    s.refresh_from_db()
    banco.refresh_from_db()
    assert s.pieza_id == banco.pk and banco.fecha == HOY + timedelta(days=1)
    assert len(res.listas) == 1


@freeze_time("2026-12-15 10:00:00-03:00")
def test_lugar_sin_pieza_ni_banco_pide_una_idea_del_formato(activo, llm, renderer, notifier):
    llm.ideas = [{"idea": "Historia nueva", "pilar": "persona", "formato": "historia", "objetivo": "confianza",
                  "tema": "proceso nuevo", "por_que": "hueco"}]
    llm.guiones = [ejemplo("historia-repetis-tareas")]
    s = slot(HOY + timedelta(days=1), "historia")

    res = preparar.preparar()

    s.refresh_from_db()
    assert s.pieza and s.pieza.formato == "historia" and s.pieza.idea == "Historia nueva"
    assert llm.calls[0][1]["contexto"]["formato_obligatorio"] == "historia"
    assert res.ideas_nuevas == [s.pieza_id] and len(res.listas) == 1


def test_apagado_no_hace_nada(settings, llm):
    settings.MARKETING_ACTIVO = False
    assert preparar.preparar().listas == []


@freeze_time("2026-12-15 10:00:00-03:00")
def test_reel_animado_del_plan_se_genera(activo, llm, renderer, notifier, settings):
    import json

    from .conftest import EJEMPLOS

    settings.VOZ_MOTOR = ""
    g = json.loads((EJEMPLOS / "reel-voz-turnos.json").read_text(encoding="utf-8"))
    del g["audio"]
    llm.guiones = [g]
    p = crear_pieza("Reel animado", formato="reel")
    slot(HOY + timedelta(days=1), "reel", pieza=p)
    res = preparar.preparar()
    assert len(res.listas) == 1


@freeze_time("2026-12-15 10:00:00-03:00")
def test_reel_hablado_que_ulises_mando_a_generar_se_reintenta(activo, llm, renderer, notifier, settings):
    import json

    from apps.marketing.models import GuionReel

    from .conftest import EJEMPLOS

    settings.VOZ_MOTOR = ""
    g = json.loads((EJEMPLOS / "reel-voz-turnos.json").read_text(encoding="utf-8"))
    del g["audio"]
    llm.guiones = [g]
    guion = GuionReel.objects.create(semana=date(2026, 12, 14), numero=1, titulo="Hablado", gancho="g", guion="x")
    hablado = slot(HOY + timedelta(days=1), "reel")
    hablado.guion = guion
    hablado.save()
    pieza = preparar.reel_desde_guion(hablado)
    RenderPieza.objects.create(pieza=pieza, version=1, estado=R.FALLIDO, error="se cortó")

    res = preparar.preparar()

    assert len(res.listas) == 1
    assert pieza.renders.filter(estado=R.LISTO).exists()
