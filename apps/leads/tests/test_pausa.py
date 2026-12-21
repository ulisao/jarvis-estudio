"""Leads en pausa (`LEADS_ACTIVO=false`): ninguna tarea automática de leads busca, puntúa ni arma dossiers."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.leads import tasks
from apps.llm import tasks as llm_tasks


@pytest.fixture
def pausa(settings):
    settings.LEADS_ACTIVO = False
    return settings


def test_prospeccion_no_corre_en_pausa(pausa, monkeypatch):
    monkeypatch.setattr(tasks, "run_prospection", lambda *a, **k: pytest.fail("no debería buscar"))
    assert tasks.prospect_weekly() == {"skipped": "pausa"}


def test_dossiers_no_corren_en_pausa(pausa, monkeypatch):
    from apps.leads import demos

    monkeypatch.setattr(demos, "correr_semana", lambda *a, **k: pytest.fail("no debería armar dossiers"))
    assert tasks.dossiers_semanales() == {"skipped": "pausa"}


def test_puntaje_no_corre_en_pausa(pausa, monkeypatch):
    monkeypatch.setattr(llm_tasks.registry, "get_lead_repository", lambda: pytest.fail("no debería puntuar"))
    assert llm_tasks.score_pending() is None


@pytest.mark.django_db
def test_seguimiento_saltea_leads_en_pausa(pausa):
    from apps.estudio import agentes
    from apps.leads.models import Lead

    estado = sorted(agentes.LEADS_ESPERAN)[0]
    lead = Lead.objects.create(nombre="Panadería", status=estado)
    Lead.objects.filter(pk=lead.pk).update(updated_at=timezone.now() - timedelta(days=30))
    assert agentes._pendientes(timezone.now(), 3) == []


@pytest.mark.django_db
def test_seguimiento_incluye_leads_prendido(settings):
    from apps.estudio import agentes
    from apps.leads.models import Lead

    settings.LEADS_ACTIVO = True
    estado = sorted(agentes.LEADS_ESPERAN)[0]
    lead = Lead.objects.create(nombre="Panadería", status=estado)
    Lead.objects.filter(pk=lead.pk).update(updated_at=timezone.now() - timedelta(days=30))
    assert [i["id"] for i in agentes._pendientes(timezone.now(), 3)] == [lead.pk]
