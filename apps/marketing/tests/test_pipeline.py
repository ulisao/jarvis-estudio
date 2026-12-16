"""Pipeline 12.M2: generar_pieza, aprobar/rechazar, limpieza. Fakes + freezegun + Celery eager."""

from decimal import Decimal

import pytest
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from freezegun import freeze_time

from apps.marketing import pipeline
from apps.marketing.models import RenderPieza
from apps.marketing.tasks import generar_pieza, limpiar_renders_viejos
from core import costs
from core.contracts.fakes import minimal_guion

from .conftest import crear_pieza, ejemplo

pytestmark = pytest.mark.django_db

R = RenderPieza.Estado


def correr(pieza_id):
    """La tarea en modo eager devuelve el id del render (o None)."""
    rid = generar_pieza.delay(pieza_id).get()
    return RenderPieza.objects.get(pk=rid) if rid else None


@pytest.mark.parametrize(
    "formato,ejemplo_nombre,archivos",
    [
        ("carrusel", "carrusel-senales-web", None),
        ("historia", "historia-repetis-tareas", None),
    ],
)
def test_camino_feliz_por_formato(activo, llm, renderer, notifier, formato, ejemplo_nombre, archivos):
    guion = ejemplo(ejemplo_nombre)
    llm.guiones = [guion]
    llm.guion_usd = 0.1234
    p = crear_pieza(formato=formato, rubro="Gastronomía", texto="brief", cta="Escribinos", es_demo=True)
    r = correr(p.id)
    p.refresh_from_db()
    assert r.estado == R.LISTO and r.version == 1 and r.error == ""
    assert r.guion == guion and r.usd == Decimal("0.1234")
    esperado = archivos or [f"{i:02d}.png" for i in range(1, len(guion["escenas"]) + 1)]
    assert r.archivos == [f"marketing/{p.id}/1/{n}" for n in esperado]
    assert renderer.calls[0][1] == f"marketing/{p.id}/1"
    for ruta in r.archivos:
        assert (activo.MEDIA_ROOT / ruta).exists()
    assert p.estado == "borrador"
    call = llm.calls[0][1]
    assert call["pieza"]["idea"] == "Idea de prueba" and call["pieza"]["formato"] == formato
    assert call["pieza"]["es_demo"] is True and call["feedback"] is None
    assert call["contexto"]["servicios"] and call["contexto"]["trabajos"] and call["contexto"]["assets"]
    assert len(notifier.sent) == 1
    assert "0.12" in notifier.sent[0].text and "Idea de prueba" in notifier.sent[0].text


def test_contexto_trae_piezas_existentes_sin_la_actual(activo, llm, renderer, notifier):
    otra = crear_pieza("Otra idea distinta", tema="otro", formato="historia", estado="programado")
    p = crear_pieza("Esta pieza")
    correr(p.id)
    existentes = llm.calls[0][1]["contexto"]["piezas_existentes"]
    assert existentes == [{"idea": otra.idea, "tema": "otro", "formato": "historia"}]


def test_version_siguiente_y_feedback_del_rechazo_anterior(activo, llm, renderer, notifier):
    p = crear_pieza()
    r1 = correr(p.id)
    pipeline.rechazar(r1, "El título es largo y no se entiende")
    p.refresh_from_db()
    assert p.estado == "idea"
    r2 = correr(p.id)
    assert r2.version == 2 and r2.estado == R.LISTO
    assert llm.calls[1][1]["feedback"] == "El título es largo y no se entiende"
    assert renderer.calls[1][1] == f"marketing/{p.id}/2"
    assert llm.calls[0][1]["feedback"] is None


def test_inactivo_no_hace_nada(settings, llm, notifier):
    settings.MARKETING_ACTIVO = False
    p = crear_pieza()
    assert correr(p.id) is None
    assert RenderPieza.objects.count() == 0 and llm.calls == [] and notifier.sent == []


def test_pieza_inexistente(activo, llm, notifier):
    assert correr(9999) is None
    assert RenderPieza.objects.count() == 0 and llm.calls == []


@pytest.mark.parametrize("formato", ["post", ""])
def test_formato_no_soportado_falla_sin_gastar(activo, llm, renderer, notifier, formato):
    p = crear_pieza(formato=formato)
    r = correr(p.id)
    p.refresh_from_db()
    assert r.estado == R.FALLIDO and "formato" in r.error
    assert llm.calls == [] and renderer.calls == []
    assert p.estado == "idea" and len(notifier.sent) == 1


def test_lock_por_pieza(activo, llm, renderer, notifier):
    p = crear_pieza()
    cache.add(f"marketing:lock:pieza:{p.id}", 1, 600)
    assert correr(p.id) is None
    assert RenderPieza.objects.count() == 0 and llm.calls == []
    q = crear_pieza("Otra")
    assert correr(q.id).estado == R.LISTO
    assert cache.get(f"marketing:lock:pieza:{q.id}") is None


def test_lock_se_libera_aun_con_falla(activo, llm, renderer, notifier):
    renderer.fail = True
    p = crear_pieza()
    correr(p.id)
    assert cache.get(f"marketing:lock:pieza:{p.id}") is None


def test_tope_mensual_falla_y_avisa_una_vez_por_dia(activo, llm, renderer, notifier):
    with freeze_time("2026-11-10 12:00:00"):
        costs.track("anthropic:sonnet", "marketing_guion", 3)
        p = crear_pieza()
        r1 = correr(p.id)
        r2 = correr(p.id)
    assert r1.estado == R.FALLIDO and "Tope mensual" in r1.error
    assert r2.estado == R.FALLIDO and r2.version == 2
    assert llm.calls == [] and renderer.calls == []
    assert len(notifier.sent) == 1 and "Tope mensual" in notifier.sent[0].text
    p.refresh_from_db()
    assert p.estado == "idea"
    with freeze_time("2026-11-11 12:00:00"):
        correr(p.id)
    assert len(notifier.sent) == 2


def test_gasto_de_otros_conceptos_no_cuenta_para_el_tope(activo, llm, renderer, notifier):
    costs.track("anthropic:haiku", "marketing_ideas", 5)
    p = crear_pieza()
    assert correr(p.id).estado == R.LISTO


def test_sin_presupuesto_falla_y_la_pieza_no_cambia(activo, llm, renderer, notifier):
    llm.guion_budget_exceeded = True
    p = crear_pieza()
    r = correr(p.id)
    p.refresh_from_db()
    assert r.estado == R.FALLIDO and "presupuesto" in r.error.lower()
    assert p.estado == "idea" and renderer.calls == []
    assert len(notifier.sent) == 1 and "presupuesto" in notifier.sent[0].text.lower()


def test_error_de_render_falla_conserva_costo_y_avisa(activo, llm, renderer, notifier):
    renderer.fail = True
    llm.guion_usd = 0.2
    p = crear_pieza()
    r = correr(p.id)
    p.refresh_from_db()
    assert r.estado == R.FALLIDO and "render" in r.error and r.usd == Decimal("0.2")
    assert r.guion and r.archivos == []
    assert p.estado == "idea"
    assert len(notifier.sent) == 1 and "render" in notifier.sent[0].text


def test_guion_invalido_falla(activo, llm, renderer, notifier):
    malo = minimal_guion()
    malo["escenas"] = malo["escenas"][:1]
    llm.guiones = [malo]
    p = crear_pieza()
    r = correr(p.id)
    p.refresh_from_db()
    assert r.estado == R.FALLIDO and "guion" in r.error.lower() and "carrusel" in r.error
    assert renderer.calls == [] and p.estado == "idea" and len(notifier.sent) == 1


def test_guion_de_otro_formato_falla(activo, llm, renderer, notifier):
    llm.guiones = [ejemplo("historia-repetis-tareas")]
    p = crear_pieza(formato="carrusel")
    r = correr(p.id)
    assert r.estado == R.FALLIDO and renderer.calls == []


def test_pieza_ya_programada_no_vuelve_a_borrador(activo, llm, renderer, notifier):
    p = crear_pieza(estado="programado")
    assert correr(p.id).estado == R.LISTO
    p.refresh_from_db()
    assert p.estado == "programado"


# --- aprobar / rechazar ---------------------------------------------------------------


def test_aprobar(activo, llm, renderer, notifier):
    r = correr(crear_pieza().id)
    pipeline.aprobar(r)
    r.refresh_from_db()
    assert r.estado == R.APROBADO
    r.pieza.refresh_from_db()
    assert r.pieza.estado == "borrador"


def test_aprobar_solo_si_esta_listo(activo, llm, renderer, notifier):
    renderer.fail = True
    r = correr(crear_pieza().id)
    with pytest.raises(ValueError):
        pipeline.aprobar(r)
    r.refresh_from_db()
    assert r.estado == R.FALLIDO


def test_rechazar_vuelve_a_idea_y_guarda_motivo(activo, llm, renderer, notifier):
    r = correr(crear_pieza().id)
    pipeline.rechazar(r, "  Muy genérico  ")
    r.refresh_from_db()
    r.pieza.refresh_from_db()
    assert r.estado == R.RECHAZADO and r.motivo_rechazo == "Muy genérico"
    assert r.pieza.estado == "idea"


def test_rechazar_pide_motivo(activo, llm, renderer, notifier):
    r = correr(crear_pieza().id)
    with pytest.raises(ValueError):
        pipeline.rechazar(r, "   ")
    r.refresh_from_db()
    assert r.estado == R.LISTO


def test_rechazar_un_aprobado(activo, llm, renderer, notifier):
    r = correr(crear_pieza().id)
    pipeline.aprobar(r)
    pipeline.rechazar(r, "Me arrepentí")
    r.refresh_from_db()
    assert r.estado == R.RECHAZADO


def test_rechazar_no_pisa_pieza_programada(activo, llm, renderer, notifier):
    r = correr(crear_pieza(estado="programado").id)
    pipeline.rechazar(r, "no")
    r.pieza.refresh_from_db()
    assert r.pieza.estado == "programado"


# --- limpieza -----------------------------------------------------------------------


def test_limpieza_borra_rechazados_y_fallidos_viejos_con_sus_archivos(activo, llm, renderer, notifier):
    p = crear_pieza()
    with freeze_time("2026-10-01 10:00:00"):
        viejo_rech = correr(p.id)
        pipeline.rechazar(viejo_rech, "no")
        RenderPieza.objects.create(pieza=p, version=2, estado=R.FALLIDO, error="x")
        viejo_listo = correr(p.id)  # versión 3, listo: no se limpia nunca
    with freeze_time("2026-10-25 10:00:00"):
        reciente = RenderPieza.objects.create(pieza=p, version=4, estado=R.FALLIDO, error="y")
    carpeta = activo.MEDIA_ROOT / "marketing" / str(p.id) / "1"
    assert carpeta.exists()
    with freeze_time("2026-11-02 10:00:00"):  # 32 días desde el 1/10; 8 desde el 25/10
        assert limpiar_renders_viejos.delay().get() == 2
    assert set(RenderPieza.objects.values_list("id", flat=True)) == {viejo_listo.id, reciente.id}
    assert not carpeta.exists()
    assert (activo.MEDIA_ROOT / "marketing" / str(p.id) / "3").exists()


def test_limpieza_no_toca_nada_fuera_de_media(activo, tmp_path):
    p = crear_pieza()
    afuera = tmp_path / "afuera"
    afuera.mkdir()
    (afuera / "x.txt").write_text("a")
    with freeze_time("2026-10-01"):
        RenderPieza.objects.create(pieza=p, version=1, estado=R.RECHAZADO, archivos=["../../afuera/x.txt"])
    with freeze_time("2026-12-01"):
        pipeline.limpiar_renders(dias=30)
    assert (afuera / "x.txt").exists() and RenderPieza.objects.count() == 0


# --- comando ------------------------------------------------------------------------


def test_comando_generar_pieza(activo, llm, renderer, notifier, capsys):
    p = crear_pieza()
    call_command("generar_pieza", str(p.id))
    assert "listo" in capsys.readouterr().out
    assert RenderPieza.objects.get().estado == R.LISTO


def test_comando_inexistente_o_inactivo(activo, settings, llm, notifier):
    with pytest.raises(CommandError):
        call_command("generar_pieza", "9999")
    p = crear_pieza()
    settings.MARKETING_ACTIVO = False
    with pytest.raises(CommandError):
        call_command("generar_pieza", str(p.id))


def test_beat_declarado(settings):
    sched = {v["task"] for v in settings.CELERY_BEAT_SCHEDULE.values()}
    assert "apps.marketing.tasks.limpiar_renders_viejos" in sched
    assert "apps.marketing.tasks.proponer_ideas_semanales" in sched
    ideas = next(v for v in settings.CELERY_BEAT_SCHEDULE.values() if v["task"].endswith("proponer_ideas_semanales"))
    assert ideas["schedule"].day_of_week == {1} and ideas["schedule"].hour == {8}


def test_guion_repetido_de_otra_pieza_falla_con_aviso_y_deja_la_pieza(activo, llm, renderer, notifier):
    guion = minimal_guion()
    otra = crear_pieza("Una web simple Lo esencial", estado="programado", tema="tema x")
    llm.guiones = [guion]
    p = crear_pieza("Idea completamente distinta")
    r = correr(p.id)
    p.refresh_from_db()
    assert r.estado == R.FALLIDO and "repetido" in r.error and otra.idea in r.error
    assert renderer.calls == [] and p.estado == "idea"
    assert len(notifier.sent) == 1 and "repetido" in notifier.sent[0].text


def test_rehacer_tras_repeticion_pasa_la_idea_repetida_como_feedback(activo, llm, renderer, notifier):
    otra = crear_pieza("Una web simple Lo esencial", estado="programado", tema="tema x")
    llm.guiones = [minimal_guion()]
    p = crear_pieza("Idea completamente distinta")
    correr(p.id)
    otra.delete()
    r2 = correr(p.id)
    assert r2.version == 2
    assert "Repetía" in llm.calls[1][1]["feedback"] and "Una web simple Lo esencial" in llm.calls[1][1]["feedback"]


def test_error_inesperado_no_deja_la_version_renderizando(activo, llm, renderer, notifier, monkeypatch):
    """2026-12-15: un PermissionError fuera de lo previsto cortó la tarea y la v2 quedó
    "Renderizando" para siempre: el panel no dejaba regenerar."""
    p = crear_pieza()

    monkeypatch.setattr(pipeline, "_generar", _con_error(pipeline._generar))
    r = correr(p.id)
    assert r.estado == R.FALLIDO and "PermissionError" in r.error
    assert not RenderPieza.objects.filter(pieza=p, estado__in=(R.PENDIENTE, R.RENDERIZANDO)).exists()


def _con_error(original):
    def envuelto(pieza):
        # Simula un fallo después de pasar a "renderizando" que no atrapa ningún except de _generar.
        RenderPieza.objects.create(pieza=pieza, version=1, estado=R.RENDERIZANDO)
        raise PermissionError(13, "Permission denied", "/app/.cache")

    return envuelto


def test_liberar_trabados_solo_los_viejos(activo):
    p = crear_pieza()
    with freeze_time("2026-12-15 21:05"):
        viejo = RenderPieza.objects.create(pieza=p, version=1, estado=R.RENDERIZANDO)
    with freeze_time("2026-12-15 22:00"):
        nuevo = RenderPieza.objects.create(pieza=p, version=2, estado=R.PENDIENTE)
        assert pipeline.liberar_trabados(p) == 1
    viejo.refresh_from_db()
    nuevo.refresh_from_db()
    assert viejo.estado == R.FALLIDO and "Generala de nuevo" in viejo.error
    assert nuevo.estado == R.PENDIENTE


def test_generar_pieza_tiene_tiempo_para_un_reel(settings):
    """2026-12-15: heredaba el límite global de 5 min y el reel moría con SoftTimeLimitExceeded."""
    assert generar_pieza.soft_time_limit > settings.MARKETING_RENDER_TIMEOUT_S + 5 * 60
    assert pipeline.LOCK_S > generar_pieza.time_limit
    assert pipeline.TRABADO_S > pipeline.LOCK_S
