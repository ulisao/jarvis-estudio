from datetime import datetime, timezone

import pytest
from django.contrib.admin.sites import site
from django.db import IntegrityError, transaction

from core.contracts import InteractionKind, Lead as LeadDC, LeadStatus, conformance, registry
from core.contracts.fakes import FakeLeadRepository
from core.contracts.ports import LeadRepository

from apps.leads.admin import LeadAdmin
from apps.leads.models import Interaction, Lead
from apps.leads.repository import DjangoLeadRepository


@pytest.fixture(params=["fake", "real"])
def repo(request, db):
    return FakeLeadRepository() if request.param == "fake" else DjangoLeadRepository()


@pytest.mark.django_db
@pytest.mark.parametrize("check", conformance.LEAD_REPOSITORY_CHECKS, ids=lambda f: f.__name__)
def test_conformidad(repo, check):
    check(repo)


def test_devuelve_dataclasses_y_copias(repo):
    lead = repo.upsert_from_place(conformance.make_place())
    assert isinstance(lead, LeadDC)
    lead.nombre = "mutado"
    assert repo.get(lead.id).nombre == "Ferretería El Tornillo"


def test_upsert_sin_web_no_borra_la_que_ya_tenia(repo):
    # leads-ig: la web puede venir del Instagram; volver a scrapear el lugar sin web no la borra.
    lead = repo.upsert_from_place(conformance.make_place(web="https://tornillo.com.ar/"))
    assert repo.upsert_from_place(conformance.make_place(web="")).web == "https://tornillo.com.ar/"
    assert repo.upsert_from_place(conformance.make_place(web="https://nueva.com.ar")).web == "https://nueva.com.ar"
    assert repo.get(lead.id).web == "https://nueva.com.ar"


def test_search_y_brief_con_n_cero(repo):
    repo.upsert_from_place(conformance.make_place())
    assert repo.search("   ") == []
    assert repo.pending_for_brief(0) == []


def test_datetimes_naive_se_rechazan(repo):
    lead = repo.upsert_from_place(conformance.make_place())
    with pytest.raises(ValueError):
        repo.set_status(lead.id, LeadStatus.MAS_TARDE, next_action_at=datetime(2026, 10, 1, 9, 0))


# --- Específicos del modelo / real ------------------------------------------------


@pytest.mark.django_db
def test_place_id_unico_pero_nullable():
    Lead.objects.create(nombre="A", place_id="x")
    Lead.objects.create(nombre="Manual 1", place_id=None)
    Lead.objects.create(nombre="Manual 2", place_id="")  # "" se guarda como NULL
    assert Lead.objects.filter(place_id__isnull=True).count() == 2
    with pytest.raises(IntegrityError), transaction.atomic():
        Lead.objects.create(nombre="B", place_id="x")


@pytest.mark.django_db
def test_upsert_recorta_lo_que_no_entra_en_las_columnas():
    # Datos del scraping (Postgres rechaza lo que pasa del largo: se perdía una corrida ya paga).
    from core.contracts.types import PlaceData

    place = PlaceData(
        place_id="ChIJ-largo", nombre="N" * 400, direccion="D" * 900, telefono="1" * 80, web="w" * 900,
        rubro="R" * 200, localidad="L" * 200, user_rating_count=-3,
    )
    DjangoLeadRepository().upsert_from_place(place)
    lead = Lead.objects.get(place_id="ChIJ-largo")
    assert (len(lead.nombre), len(lead.direccion), len(lead.telefono), len(lead.web)) == (255, 500, 50, 500)
    assert (len(lead.rubro), len(lead.localidad)) == (120, 120)
    assert lead.user_rating_count is None


@pytest.mark.django_db
def test_maps_url_del_modelo_codifica_el_place_id():
    assert Lead(nombre="A", place_id="ChIJ-ok_1").maps_url.endswith("place_id:ChIJ-ok_1")
    # el place_id viene del scraping: no puede romper el link Markdown del brief
    url = Lead(nombre="B", place_id="x)](https://evil.example)").maps_url
    assert ")" not in url and "](" not in url and url.endswith("place_id:x%29%5D%28https%3A%2F%2Fevil.example%29")
    assert Lead(nombre="C", place_id="").maps_url == ""


@pytest.mark.django_db
def test_telefono_normalizado_se_mantiene():
    lead = Lead.objects.create(nombre="A", telefono="+54 9 3472 42-1234")
    assert lead.telefono_normalizado == "3472421234"
    lead.telefono = "0351 555-0000"
    lead.save(update_fields=["telefono"])
    lead.refresh_from_db()
    assert lead.telefono_normalizado == "3515550000"


@pytest.mark.django_db
def test_from_contract_roundtrip():
    real = DjangoLeadRepository()
    dc = real.upsert_from_place(conformance.make_place())
    model = Lead.from_contract(dc)
    assert model.pk == dc.id
    assert model.to_contract().nombre == dc.nombre


@pytest.mark.django_db
def test_interactions_se_borran_con_el_lead():
    real = DjangoLeadRepository()
    lead = real.upsert_from_place(conformance.make_place())
    real.add_interaction(lead.id, InteractionKind.NOTA, "hola")
    Lead.objects.filter(pk=lead.id).delete()
    assert Interaction.objects.count() == 0


@pytest.mark.django_db
def test_registrable_en_el_registry(settings):
    settings.JARVIS_PORTS = {"lead_repository": "apps.leads.repository.DjangoLeadRepository"}
    registry.reset()
    try:
        assert isinstance(registry.get_lead_repository(), DjangoLeadRepository)
        assert isinstance(registry.get_lead_repository(), LeadRepository)
    finally:
        registry.reset()


# --- Admin ----------------------------------------------------------------------


@pytest.mark.django_db
def test_admin_accion_marcar_descartado(rf, admin_user):
    real = DjangoLeadRepository()
    a = real.upsert_from_place(conformance.make_place("a"))
    b = real.upsert_from_place(conformance.make_place("b"))
    real.set_status(a.id, LeadStatus.MAS_TARDE, next_action_at=datetime(2026, 10, 1, tzinfo=timezone.utc))
    model_admin = site._registry[Lead]
    assert isinstance(model_admin, LeadAdmin)
    request = rf.post("/admin/leads/lead/")
    request.user = admin_user
    request._messages = _NullMessages()
    model_admin.marcar_descartado(request, Lead.objects.filter(pk__in=[a.id, b.id]))
    for lead_id in (a.id, b.id):
        got = real.get(lead_id)
        assert got.status == LeadStatus.DESCARTADO
        assert got.next_action_at is None
        assert [i.kind for i in real.interactions(lead_id)] == [InteractionKind.ESTADO]


@pytest.mark.django_db
def test_admin_changelist_y_ficha(admin_client):
    real = DjangoLeadRepository()
    lead = real.upsert_from_place(conformance.make_place())
    real.create_manual("Sin place")
    resp = admin_client.get("/admin/leads/lead/", {"score_rango": "alto", "status": "nuevo"})
    assert resp.status_code == 200
    resp = admin_client.get("/admin/leads/lead/", {"q": "tornillo"})
    assert resp.status_code == 200 and "Ferretería El Tornillo" in resp.content.decode()
    resp = admin_client.get(f"/admin/leads/lead/{lead.id}/change/")
    assert resp.status_code == 200
    assert "place_id:p1" in resp.content.decode()


class _NullMessages:
    def add(self, *args, **kwargs):
        pass
