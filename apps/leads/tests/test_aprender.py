"""Jarvis aprende de los descartes de Ulises (apps/leads/aprender.py)."""

import pytest

from apps.leads import aprender, resultados
from apps.leads.models import Interaction, Lead, ReglaLead, SearchTarget
from apps.leads.repository import DjangoLeadRepository
from core.contracts import types as ct

pytestmark = pytest.mark.django_db
R = ReglaLead.Estado


def _lead(nombre="X", rubro="Peluquería", localidad="Leones, Córdoba", score=70, **kw):
    return Lead.objects.create(nombre=nombre, rubro=rubro, localidad=localidad, score=score, score_ia=score,
                               status=kw.pop("status", "sugerido"), **kw)


def _descartar(n, rubro="Peluquería", motivo="Rubro que no me sirve", **kw):
    for i in range(n):
        aprender.descartar(_lead(f"{rubro} {i}", rubro=rubro, **kw), motivo)


def test_descartar_guarda_motivo_y_historial():
    lead = _lead()
    aprender.descartar(lead, "Muy chico")
    lead.refresh_from_db()
    assert lead.status == "descartado" and lead.descarte_motivo == "Muy chico" and lead.descartado_en
    assert Interaction.objects.filter(lead=lead, text="Descartado: Muy chico").exists()


def test_dos_descartes_no_alcanzan_tres_proponen_regla():
    _descartar(2)
    assert aprender.detectar() == []
    _descartar(1)
    nuevas = aprender.detectar()
    assert [(r.campo, r.valor, r.estado, r.negativos) for r in nuevas] == [("rubro", "Peluquería", "propuesta", 3)]
    assert nuevas[0].motivos == ["Rubro que no me sirve"]
    assert aprender.detectar() == []  # no la duplica


def test_no_propone_si_el_rubro_tambien_funciona():
    _descartar(3)
    resultados.registrar(_lead("Buena"), "cerro")
    assert not ReglaLead.objects.filter(campo="rubro").exists() or aprender.detectar() == []
    assert not ReglaLead.objects.filter(campo="rubro", valor="Peluquería").exists()


def test_no_le_interesa_en_la_visita_cuenta_como_descarte():
    for i in range(3):
        resultados.registrar(_lead(f"P{i}"), "no_interesa", "Muy caro")
    (regla,) = [r for r in aprender.detectar() if r.campo == "rubro"]
    assert regla.motivos == ["Muy caro"]


def test_descarte_automatico_404_no_cuenta():
    for i in range(3):
        _lead(f"P{i}", status="descartado")  # sin descartado_en: no lo descartó Ulises
    assert aprender.detectar() == []


def test_bajar_ajusta_puntajes_actuales_y_futuros():
    _descartar(3)
    (regla,) = aprender.detectar()
    abierto = _lead("Abierto", score=80)
    otro = _lead("Otro rubro", rubro="Ferretería", score=80)
    out = aprender.decidir(regla, R.BAJAR)
    abierto.refresh_from_db(), otro.refresh_from_db()
    assert out["puntajes"] == 1 and abierto.score == 55 and abierto.score_ia == 80 and otro.score == 80

    nuevo = Lead.objects.create(nombre="Nueva", rubro="Peluquería")
    guardado = DjangoLeadRepository().save_score(nuevo.pk, ct.LeadScore(nuevo.pk, 10, "sin web", ct.ServiceKind.LANDING))
    nuevo.refresh_from_db()
    assert guardado.score == 0 and nuevo.score_ia == 10  # nunca baja de 0
    assert "Aprendido" in nuevo.motivo and "Peluquería" in nuevo.motivo

    aprender.decidir(regla, R.RECHAZADA)  # deshacer
    abierto.refresh_from_db()
    assert abierto.score == 80


def test_bloquear_pausa_busquedas_descarta_sin_tocar_y_frena_los_nuevos():
    t1 = SearchTarget.objects.create(rubro="Peluquería", localidad="Leones, Córdoba")
    t2 = SearchTarget.objects.create(rubro="Peluquería", localidad="Marcos Juárez, Córdoba")
    t3 = SearchTarget.objects.create(rubro="Ferretería", localidad="Leones, Córdoba")
    SearchTarget.objects.exclude(pk__in=[t1.pk, t2.pk, t3.pk]).delete()  # las sembradas por migración
    _descartar(3)
    (regla,) = aprender.detectar()
    sugerido = _lead("Sugerido")
    a_contactar = _lead("La elegí yo", status="contactar")
    out = aprender.decidir(regla, R.BLOQUEAR)
    sugerido.refresh_from_db(), a_contactar.refresh_from_db()
    assert sugerido.status == "descartado" and a_contactar.status == "contactar"
    assert out == {"puntajes": 2, "descartados": 1, "busquedas_pausadas": 2, "busquedas_reactivadas": 0}
    assert set(SearchTarget.objects.filter(activo=True)) == {t3}
    assert "no busco más" in aprender.mensaje_decision(regla, out)

    lead = DjangoLeadRepository().upsert_from_place(ct.PlaceData(
        place_id="p-nuevo", nombre="Pelu nueva", rubro="Peluquería", localidad="Leones, Córdoba"))
    assert lead.status == ct.LeadStatus.DESCARTADO
    assert Interaction.objects.filter(lead_id=lead.id, extra__accion="descartado_solo").exists()
    assert aprender.resumen()["descartados_solos"] == 2

    # Deshacer reactiva solo las búsquedas que pausó la regla.
    out = aprender.decidir(regla, R.BAJAR)
    assert out["busquedas_reactivadas"] == 2
    assert set(SearchTarget.objects.filter(activo=True)) == {t1, t2, t3}


def test_rechazada_se_vuelve_a_proponer_si_los_descartes_se_duplican():
    _descartar(3)
    (regla,) = aprender.detectar()
    aprender.decidir(regla, R.RECHAZADA)
    _descartar(2, motivo="otra")
    assert [r for r in aprender.detectar() if r.campo == "rubro"] == []
    _descartar(1, motivo="otra")
    (de_nuevo,) = [r for r in aprender.detectar() if r.campo == "rubro"]
    assert de_nuevo.pk == regla.pk and de_nuevo.estado == R.PROPUESTA


def test_localidad_y_tamano_solo_aprenden_de_su_motivo():
    # Descartes por otra cosa en la misma localidad no proponen dejar de buscar ahí.
    for i in range(4):
        aprender.descartar(_lead(f"R{i}", rubro=f"Rubro {i}", localidad="Cerca"), "Rubro que no me sirve")
    assert not [r for r in aprender.detectar() if r.campo != "rubro"]
    for i in range(3):
        aprender.descartar(_lead(f"L{i}", rubro=f"Otro {i}", localidad="Lejos", user_rating_count=3), "Muy lejos")
    assert {(r.campo, r.valor) for r in aprender.detectar()} == {("localidad", "Lejos")}
    for i in range(3):
        aprender.descartar(_lead(f"C{i}", rubro=f"Otro {i}", localidad="Cerca", user_rating_count=5), "Muy chico")
    assert {(r.campo, r.valor) for r in aprender.detectar()} == {("tamano", "chico")}
    assert "menos de 15 reseñas" in aprender.describir(ReglaLead.objects.get(campo="tamano"))
    # "Muy lejos" no cuenta contra el rubro.
    for i in range(3):
        aprender.descartar(_lead(f"K{i}", rubro="Kiosco", localidad="Otro lado"), "Muy lejos")
    assert not ReglaLead.objects.filter(campo="rubro", valor="Kiosco").exists()


def test_decidir_opcion_invalida():
    _descartar(3)
    (regla,) = aprender.detectar()
    with pytest.raises(ValueError):
        aprender.decidir(regla, "cualquiera")
