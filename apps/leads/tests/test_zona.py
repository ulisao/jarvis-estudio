"""Tests de 10.D2: matcher de zona y comandos de limpieza / repuntuación."""

from io import StringIO

import pytest
from django.core.management import call_command

from apps.leads import zona
from apps.leads.models import Interaction, Lead
from apps.llm.models import ScoreBatch


# --- matcher ------------------------------------------------------------------


@pytest.mark.parametrize(
    "localidad,address,esperado",
    [
        ("Marcos Juárez, Córdoba", "Belgrano 10, X2580 Marcos Juárez, Córdoba, Argentina", True),
        ("Marcos Juárez, Córdoba", "8VRG+FG, Marcos Juárez, Córdoba, Argentina", True),
        ("Marcos Juárez, Córdoba", "belgrano 10, marcos juarez, cordoba", True),  # sin acentos/caso
        ("Marcos Juárez, Córdoba", "Belgrano 10, Marcos Juárez, Córdoba Province, Argentina", True),
        # la trampa: contiene "general roca" y "córdoba" pero no es el pueblo ni la provincia
        ("General Roca, Córdoba", "Paso Córdoba, General Roca, Río Negro, Argentina", False),
        ("General Roca, Córdoba", "Av. Roca 100, R8332 General Roca, Río Negro, Argentina", False),
        ("General Roca, Córdoba", "Mitre 5, X5900 General Roca, Córdoba, Argentina", True),
        ("Saira, Córdoba", "Obispo Trejo 1, Córdoba, Córdoba, Argentina", False),
        ("Camilo Aldao, Córdoba", "Av. Colón 20, Nueva Córdoba, Córdoba, Argentina", False),
        ("Leones", "San Martín 1, Leones, Córdoba, Argentina", True),  # sin provincia: solo pueblo
        ("Leones", "San Martín 1, Marcos Juárez, Córdoba, Argentina", False),
        ("Leones, Córdoba", "", False),  # desconocido -> fuera
        ("Leones, Córdoba", "Leones", False),  # no parseable
    ],
)
def test_en_zona_por_direccion(localidad, address, esperado):
    assert zona.en_zona(localidad, address=address)[0] is esperado


def test_en_zona_prefiere_campos_estructurados():
    ok, _ = zona.en_zona("Leones, Córdoba", city="Leones", state="Córdoba", address="")
    assert ok
    ok, motivo = zona.en_zona("General Roca, Córdoba", city="General Roca", state="Río Negro", address="X")
    assert not ok and motivo


def test_en_zona_sin_localidad_objetivo_no_filtra():
    assert zona.en_zona("", address="cualquiera")[0] is True


def test_listado_sin_negocio():
    assert zona.listado_sin_negocio("Saira", "Saira, Córdoba", "")
    assert not zona.listado_sin_negocio("Saira", "Saira, Córdoba", "Ferretería")
    assert not zona.listado_sin_negocio("Kiosco Saira", "Saira, Córdoba", "")


# --- comandos -------------------------------------------------------------------


def _lead(nombre, status="nuevo", direccion="Mitre 5, X5900 General Roca, Río Negro, Argentina", **kw):
    n = Lead.objects.count()
    return Lead.objects.create(
        nombre=nombre, status=status, place_id=f"pid{n}", localidad="General Roca, Córdoba",
        direccion=direccion, **kw,
    )


def _run(cmd, *args):
    out = StringIO()
    call_command(cmd, *args, stdout=out)
    return out.getvalue()


@pytest.mark.django_db
def test_limpiar_dry_run_no_borra():
    lead = _lead("Fuera")
    out = _run("limpiar_fuera_de_zona")
    assert Lead.objects.filter(pk=lead.pk).exists()
    assert "Fuera" in out and "Mitre 5" in out


@pytest.mark.django_db
def test_limpiar_aplicar_borra_solo_no_trabajados_fuera_de_zona():
    ok_dentro = _lead("Dentro", direccion="Mitre 5, X5900 General Roca, Córdoba, Argentina")
    fuera_nuevo = _lead("FueraN", "nuevo")
    fuera_sug = _lead("FueraS", "sugerido")
    protegidos = [
        _lead(f"P{s}", s)
        for s in ("contactar", "contactado", "reunion", "cliente", "descartado", "mas_tarde")
    ]
    con_hist = _lead("ConHistorial", "sugerido")
    Interaction.objects.create(lead=con_hist, kind="nota", text="x")
    _run("limpiar_fuera_de_zona", "--aplicar")
    assert Lead.objects.filter(pk=ok_dentro.pk).exists()
    assert not Lead.objects.filter(pk__in=[fuera_nuevo.pk, fuera_sug.pk]).exists()
    assert Lead.objects.filter(pk__in=[p.pk for p in protegidos]).count() == len(protegidos)
    assert Lead.objects.filter(pk=con_hist.pk).exists()


@pytest.mark.django_db
def test_limpiar_borra_listado_sin_negocio():
    lead = Lead.objects.create(
        nombre="General Roca", localidad="General Roca, Córdoba", types=[],
        direccion="Mitre 5, X5900 General Roca, Córdoba, Argentina", place_id="x1",
    )
    _run("limpiar_fuera_de_zona", "--aplicar")
    assert not Lead.objects.filter(pk=lead.pk).exists()


@pytest.mark.django_db
def test_repuntuar_dry_run_no_escribe():
    lead = _lead("A", "sugerido", score=85, motivo="m", servicio_sugerido="landing")
    _run("repuntuar")
    lead.refresh_from_db()
    assert (lead.status, lead.score, lead.motivo, lead.servicio_sugerido) == ("sugerido", 85, "m", "landing")


@pytest.mark.django_db
def test_repuntuar_aplicar_limpia_y_vuelve_a_nuevo_solo_no_trabajados():
    sug = _lead("A", "sugerido", score=85, motivo="m", servicio_sugerido="landing")
    contactado = _lead("B", "contactado", score=90, motivo="m", servicio_sugerido="landing")
    descartado = _lead("C", "descartado", score=10, motivo="m")
    _run("repuntuar", "--aplicar")
    sug.refresh_from_db()
    assert (sug.status, sug.score, sug.motivo, sug.servicio_sugerido) == ("nuevo", None, "", None)
    contactado.refresh_from_db()
    assert (contactado.status, contactado.score) == ("contactado", 90)
    descartado.refresh_from_db()
    assert (descartado.status, descartado.score) == ("descartado", 10)


@pytest.mark.django_db
def test_repuntuar_aborta_con_batch_abierto():
    lead = _lead("A", "sugerido", score=85)
    ScoreBatch.objects.create(batch_id="b1", lead_ids=[lead.pk])
    out = _run("repuntuar", "--aplicar")
    lead.refresh_from_db()
    assert lead.score == 85 and lead.status == "sugerido"
    assert "batch" in out.lower()
