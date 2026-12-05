"""1.I3: `score_pending` / `collect_scores` con fakes de repositorio y de LLM."""

from datetime import timedelta

import pytest
from django.contrib import admin
from django.utils import timezone

from apps.llm import tasks
from apps.llm.models import ScoreBatch
from core.contracts import registry
from core.contracts.fakes import FakeLeadRepository, FakeLLMClient
from core.contracts.ports import BatchNotReady
from core.contracts.types import LeadScore, LeadStatus, PlaceData, ServiceKind

pytestmark = pytest.mark.django_db


def place(n, web=""):
    return PlaceData(place_id=f"p{n}", nombre=f"Comercio {n}", web=web, rubro="kiosco", localidad="Marcos Juárez")


@pytest.fixture
def repo():
    repo = FakeLeadRepository()
    with registry.override("lead_repository", repo):
        yield repo


def use_llm(**kwargs):
    return registry.override("llm_client", FakeLLMClient(**kwargs))


def status_of(repo, lead_id):
    return repo.get(lead_id).status


def calls(llm, method):
    return [kw for name, kw in llm.calls if name == method]


def test_flujo_completo(repo):
    sin_web = repo.upsert_from_place(place(1))
    con_web = repo.upsert_from_place(place(2, web="https://x.com.ar"))
    ya_sugerido = repo.upsert_from_place(place(3))
    repo.set_status(ya_sugerido.id, LeadStatus.SUGERIDO)

    with use_llm(pending_polls=1) as llm:
        # domingo 04:00: nuevo → batch abierto
        batch_id = tasks.score_pending()
        assert batch_id == "fake-batch-1"
        batch = ScoreBatch.objects.get()
        assert (batch.batch_id, batch.status) == (batch_id, ScoreBatch.Status.ABIERTO)
        assert batch.lead_ids == [sin_web.id, con_web.id]
        assert [lead.id for lead in llm.batches[batch_id]] == [sin_web.id, con_web.id]

        # primera pasada: BatchNotReady → sigue abierto, nada guardado
        assert tasks.collect_scores() == {"cerrados": 0, "pendientes": 1, "vencidos": 0, "errores": 0}
        batch.refresh_from_db()
        assert batch.status == ScoreBatch.Status.ABIERTO
        assert repo.get(sin_web.id).score is None
        assert status_of(repo, sin_web.id) == LeadStatus.NUEVO

        # mientras está abierto, otro score_pending no duplica gasto
        assert tasks.score_pending() is None
        assert len(calls(llm, "score_leads_batch")) == 1

        # segunda pasada: listo → scores guardados, sugerido, batch cerrado
        assert tasks.collect_scores()["cerrados"] == 1
        batch.refresh_from_db()
        assert batch.status == ScoreBatch.Status.CERRADO
        assert batch.closed_at is not None
        assert (batch.results_count, batch.discarded_count) == (2, 0)
        a, b = repo.get(sin_web.id), repo.get(con_web.id)
        assert (a.score, a.servicio_sugerido, a.status) == (85, ServiceKind.LANDING, LeadStatus.SUGERIDO)
        assert (b.score, b.status) == (20, LeadStatus.SUGERIDO)
        assert b.motivo == "Web moderna"

        # segunda corrida: nada nuevo, nada que cobrar, no duplica
        n_collect = len(calls(llm, "collect_batch"))
        assert tasks.score_pending() is None
        assert tasks.collect_scores() == {"cerrados": 0, "pendientes": 0, "vencidos": 0, "errores": 0}
        assert len(calls(llm, "score_leads_batch")) == 1
        assert len(calls(llm, "collect_batch")) == n_collect
        assert ScoreBatch.objects.count() == 1


def test_leads_nuevos_despues_van_en_otro_batch_sin_repetir(repo):
    first = repo.upsert_from_place(place(1))
    with use_llm(pending_polls=5) as llm:
        tasks.score_pending()
        second = repo.upsert_from_place(place(2))
        batch_id = tasks.score_pending()
        assert [lead.id for lead in llm.batches[batch_id]] == [second.id]
        assert ScoreBatch.objects.filter(status=ScoreBatch.Status.ABIERTO).count() == 2
        assert first.id not in ScoreBatch.objects.get(batch_id=batch_id).lead_ids


def test_sin_leads_no_llama(repo):
    repo.set_status(repo.upsert_from_place(place(1)).id, LeadStatus.DESCARTADO)
    with use_llm() as llm:
        assert tasks.score_pending() is None
        assert tasks.collect_scores()["cerrados"] == 0
    assert llm.calls == []
    assert ScoreBatch.objects.count() == 0


def test_sin_presupuesto_loguea_y_no_reintenta(repo, caplog):
    lead = repo.upsert_from_place(place(1))
    with use_llm(budget_exceeded=True) as llm:
        assert tasks.score_pending() is None
    assert "sin presupuesto" in caplog.text
    assert llm.calls == [] and ScoreBatch.objects.count() == 0
    assert status_of(repo, lead.id) == LeadStatus.NUEVO


def test_un_error_de_la_api_al_mandar_el_batch_avisa(repo):
    from django.core.cache import cache

    from core.contracts.fakes import FakeNotifier

    cache.clear()
    repo.upsert_from_place(place(1))

    class Rota(FakeLLMClient):
        def score_leads_batch(self, leads):
            raise ConnectionError("api caída")

    notifier = FakeNotifier()
    with registry.override("llm_client", Rota()), registry.override("notifier", notifier):
        assert tasks.score_pending() is None
    assert "No pude mandar a puntuar 1 lead" in notifier.sent[-1].text
    assert ScoreBatch.objects.count() == 0
    cache.clear()


def test_batch_vencido_pasa_a_fallido_y_libera_leads(repo):
    lead = repo.upsert_from_place(place(1))
    with use_llm(pending_polls=99) as llm:
        old_id = tasks.score_pending()
        ScoreBatch.objects.filter(batch_id=old_id).update(created_at=timezone.now() - timedelta(hours=30))
        assert tasks.collect_scores() == {"cerrados": 0, "pendientes": 0, "vencidos": 1, "errores": 0}
        old = ScoreBatch.objects.get(batch_id=old_id)
        assert old.status == ScoreBatch.Status.FALLIDO and old.closed_at is not None
        assert calls(llm, "collect_batch") == []  # vencido: no se consulta
        # el lead vuelve a estar disponible
        new_id = tasks.score_pending()
        assert new_id != old_id
        assert [x.id for x in llm.batches[new_id]] == [lead.id]


def test_batch_de_28_horas_sigue_abierto(repo):
    repo.upsert_from_place(place(1))
    with use_llm(pending_polls=99):
        batch_id = tasks.score_pending()
        ScoreBatch.objects.filter(batch_id=batch_id).update(created_at=timezone.now() - timedelta(hours=28))
        assert tasks.collect_scores()["pendientes"] == 1
    assert ScoreBatch.objects.get().status == ScoreBatch.Status.ABIERTO


def test_descartados_y_estado_cambiado_mientras_tanto(repo):
    ok = repo.upsert_from_place(place(1))
    invalido = repo.upsert_from_place(place(2))
    decidido = repo.upsert_from_place(place(3))
    llm = FakeLLMClient()
    with registry.override("llm_client", llm):
        batch_id = tasks.score_pending()
        # la API descartó una respuesta inválida (no viene en collect_batch)
        llm.batches[batch_id] = [lead for lead in llm.batches[batch_id] if lead.id != invalido.id]
        # Ulises descartó un lead a mano mientras el batch corría
        repo.set_status(decidido.id, LeadStatus.DESCARTADO)
        tasks.collect_scores()
    batch = ScoreBatch.objects.get()
    assert (batch.status, batch.results_count, batch.discarded_count) == (ScoreBatch.Status.CERRADO, 2, 1)
    assert status_of(repo, ok.id) == LeadStatus.SUGERIDO
    assert status_of(repo, invalido.id) == LeadStatus.NUEVO  # vuelve el domingo que viene
    assert repo.get(decidido.id).score == 85 and status_of(repo, decidido.id) == LeadStatus.DESCARTADO


def test_score_de_lead_ajeno_o_borrado_se_ignora(repo):
    lead = repo.upsert_from_place(place(1))
    llm = FakeLLMClient()
    with registry.override("llm_client", llm):
        batch_id = tasks.score_pending()
        llm.collect_batch = lambda _id: [
            LeadScore(lead.id, 60, "ok", ServiceKind.LANDING),
            LeadScore(999, 60, "ajeno", ServiceKind.LANDING),
        ]
        del repo.leads[lead.id]
        tasks.collect_scores()
    batch = ScoreBatch.objects.get(batch_id=batch_id)
    assert (batch.status, batch.results_count, batch.discarded_count) == (ScoreBatch.Status.CERRADO, 0, 1)


def test_error_de_api_deja_el_batch_abierto(repo):
    repo.upsert_from_place(place(1))
    llm = FakeLLMClient()
    with registry.override("llm_client", llm):
        tasks.score_pending()

        def boom(_id):
            raise ConnectionError("api caída")

        llm.collect_batch = boom
        assert tasks.collect_scores()["errores"] == 1
    assert ScoreBatch.objects.get().status == ScoreBatch.Status.ABIERTO


def test_varios_batches_abiertos_se_cobran_por_separado(repo):
    repo.upsert_from_place(place(1))
    llm = FakeLLMClient()
    with registry.override("llm_client", llm):
        first = tasks.score_pending()
        repo.upsert_from_place(place(2))
        second = tasks.score_pending()
        real = llm.collect_batch

        def only_second(batch_id):
            if batch_id == first:
                raise BatchNotReady(batch_id)
            return real(batch_id)

        llm.collect_batch = only_second
        assert tasks.collect_scores() == {"cerrados": 1, "pendientes": 1, "vencidos": 0, "errores": 0}
    assert ScoreBatch.objects.get(batch_id=second).status == ScoreBatch.Status.CERRADO
    assert ScoreBatch.objects.get(batch_id=first).status == ScoreBatch.Status.ABIERTO


def test_tareas_registradas_con_nombre():
    assert tasks.score_pending.name == "apps.llm.tasks.score_pending"
    assert tasks.collect_scores.name == "apps.llm.tasks.collect_scores"


def test_por_celery_eager(repo):
    repo.upsert_from_place(place(1))
    with use_llm():
        batch_id = tasks.score_pending.delay().get()
        assert tasks.collect_scores.delay().get()["cerrados"] == 1
    assert ScoreBatch.objects.get(batch_id=batch_id).status == ScoreBatch.Status.CERRADO


def test_admin_solo_lectura(rf):
    model_admin = admin.site._registry[ScoreBatch]
    request = rf.get("/")
    assert not model_admin.has_add_permission(request)
    assert not model_admin.has_change_permission(request)
    assert not model_admin.has_delete_permission(request)
