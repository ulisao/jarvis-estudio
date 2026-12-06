"""`manage.py simular_semana`: corre los pasos en orden y espera el puntaje (tareas falsas)."""

from io import StringIO

import pytest
from django.core.management import call_command

from apps.estudio.management.commands import simular_semana as cmd
from apps.llm.models import ScoreBatch
from core.contracts import registry
from core.contracts.fakes import FakeNotifier

pytestmark = pytest.mark.django_db


class _Res:
    def __init__(self, ok, result):
        self._ok, self.result = ok, result

    def successful(self):
        return self._ok


class _Tarea:
    def __init__(self, nombre, orden, fallar=False, efecto=None):
        self.nombre, self.orden, self.fallar, self.efecto = nombre, orden, fallar, efecto

    def apply(self):
        self.orden.append(self.nombre)
        if self.efecto:
            self.efecto()
        return _Res(not self.fallar, RuntimeError("boom") if self.fallar else "ok")


@pytest.fixture
def notifier():
    fake = FakeNotifier()
    with registry.override("notifier", fake):
        yield fake


@pytest.fixture
def tareas(monkeypatch):
    orden: list[str] = []
    especiales: dict[str, dict] = {}

    def fake(nombre):
        return _Tarea(nombre.rsplit(".", 1)[-1], orden, **especiales.get(nombre, {}))

    monkeypatch.setattr(cmd, "_tarea", fake)
    monkeypatch.setattr(cmd.time, "sleep", lambda s: None)
    return orden, especiales


def test_corre_todo_en_orden_y_avisa(tareas, notifier):
    orden, _ = tareas
    call_command("simular_semana", stdout=StringIO())
    assert orden == [
        "prospect_weekly", "score_pending", "collect_scores", "sincronizar_metricas_ig", "revision_semanal",
        "radar_semanal", "dossiers_semanales", "proponer_ideas_semanales", "guiones_reels_semana",
        "generar_piezas_semana", "plan_semanal", "procesar_videos_entrada", "entrega_semanal", "seguimiento_leads", "daily_brief",
    ]
    assert "Simulación de semana terminada" in notifier.last.text


def test_espera_hasta_cobrar_el_puntaje(tareas, notifier):
    orden, especiales = tareas
    batch = ScoreBatch.objects.create(batch_id="b1", lead_ids=[])
    llamadas = {"n": 0}

    def cobrar():
        llamadas["n"] += 1
        if llamadas["n"] == 3:
            ScoreBatch.objects.filter(pk=batch.pk).update(status=ScoreBatch.Status.CERRADO)

    especiales["apps.llm.tasks.collect_scores"] = {"efecto": cobrar}
    call_command("simular_semana", "--saltear", "prospeccion", stdout=StringIO())
    assert orden.count("collect_scores") == 3
    assert orden.index("collect_scores") < orden.index("sincronizar_metricas_ig")


def test_un_paso_que_falla_no_corta_y_desde_retoma(tareas, notifier):
    orden, especiales = tareas
    especiales["apps.marketing.tasks.radar_semanal"] = {"fallar": True}
    call_command("simular_semana", "--desde", "radar", stdout=StringIO())
    assert orden[0] == "radar_semanal" and orden[-1] == "daily_brief"
    assert "❌ Radar" in notifier.last.text
