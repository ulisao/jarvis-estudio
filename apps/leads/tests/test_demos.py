from __future__ import annotations

from decimal import Decimal

import pytest

from apps.leads import demos, tasks
from apps.leads.models import Interaction, Lead
from apps.llm import dossier as dz
from core import costs
from core.contracts.fakes import FakeNotifier
from core.contracts.ports import BudgetExceeded

HTML = '<!doctype html><html lang="es"><body>{fotos}<a href="https://wa.me/1">WA</a></body></html>'


def dossier(necesidad="landing", **extra):
    return {"resumen": "Mueblería con catálogo en Instagram.", "necesidad": necesidad, "por_que": "Compara antes.",
            "dolores": [{"texto": "Sin web", "fuente": "su web"}], "objeciones": [], "apertura": "Vi tus muebles.",
            "datos_para_demo": {}, "fuentes": ["https://a.com"], "busquedas": 2, "usd": 0.05, **extra}


class FakeLLM:
    def __init__(self, necesidad="landing", *, landing_error=None, dossier_error=None):
        self.necesidad, self.landing_error, self.dossier_error = necesidad, landing_error, dossier_error
        self.calls: list[tuple] = []

    def investigar_lead(self, lead, *, max_busquedas):
        self.calls.append(("dossier", lead["nombre"], max_busquedas))
        if self.dossier_error:
            raise self.dossier_error
        return dossier(self.necesidad)

    def generar_demo_landing(self, contexto, fotos):
        self.calls.append(("landing", contexto["tipo_de_demo"], len(fotos)))
        if self.landing_error:
            raise self.landing_error
        marcas = "".join(f'<img src="{{{{FOTO_{i + 1}}}}}">' for i in range(len(fotos)))
        return HTML.format(fotos=marcas), 0.2

    def generar_demo_bot(self, contexto):
        self.calls.append(("bot",))
        return {"nombre_bot": "Bot", "saludo": "Hola <b>", "derivacion": "Persona",
                "preguntas_frecuentes": [{"pregunta": "¿Horario?", "respuesta": "Lo confirma una persona."}],
                "conversacion": [{"de": "cliente", "texto": "Hola"}, {"de": "bot", "texto": "¡Hola!"}]}, 0.01


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.DEMOS_TOPE_MENSUAL_USD = 6
    return tmp_path


def lead(db, nombre="Mueblería Roble", score=85, status="sugerido", **extra):
    return Lead.objects.create(nombre=nombre, score=score, status=status, rubro="mueblería",
                               localidad="Marcos Juárez, Córdoba", telefono="03472 123456", **extra)


def test_candidatos_los_mejores_sin_dossier(db, settings):
    settings.DEMOS_SCORE_MIN = 70
    a = lead(db, "A", 90)
    b = lead(db, "B", 80, status="contactar")
    lead(db, "C", 95, dossier={"resumen": "ya"})
    lead(db, "D", 60)
    lead(db, "E", 99, status="descartado")
    lead(db, "F", 75)
    assert [l.pk for l in demos.candidatos(2)] == [a.pk, b.pk]


def test_landing_con_fotos_del_instagram_confirmado(db, media):
    fotos = media / "instagram" / "1"
    fotos.mkdir(parents=True)
    (fotos / "00.jpg").write_bytes(b"\xff\xd8jpeg")
    l = lead(db, instagram="roble", instagram_estado=Lead.IGEstado.CONFIRMADO,
             instagram_perfil={"bio": "Muebles a medida", "posts": ["instagram/1/00.jpg", "../fuera.jpg"]})
    llm = FakeLLM("landing")
    demos.procesar(l, llm)
    l.refresh_from_db()
    assert l.dossier["necesidad"] == "landing" and l.demo["estado"] == "lista" and l.demo["tipo"] == "landing"
    html = demos.ruta_demo(l).read_text()
    assert "data:image/jpeg;base64," in html and "{{FOTO_1}}" not in html
    assert ("landing", "landing", 1) in llm.calls
    assert Interaction.objects.filter(lead=l, text__startswith="Dossier:").exists()


def test_contexto_de_la_demo_trae_whatsapp_y_no_las_fuentes(db):
    l = lead(db, dossier=dossier())
    ctx = demos.contexto_demo(l, "landing")
    assert ctx["telefono_whatsapp"] == "5493472123456"
    assert "fuentes" not in ctx["dossier"] and "usd" not in ctx["dossier"]


def test_ecommerce_no_se_construye_y_pide_confirmacion(db):
    l = lead(db)
    llm = FakeLLM("ecommerce")
    demos.procesar(l, llm)
    assert l.demo == {"estado": "a_confirmar", "tipo": "ecommerce"}
    assert [c[0] for c in llm.calls] == ["dossier"]
    texto, botones, media = demos.aviso(l)
    assert "tienda online" in texto and botones[0][0].callback_data == f"demo:{l.pk}:construir" and media == []


def test_construir_confirmado_arma_la_tienda_y_avisa(db):
    l = lead(db, dossier=dossier("ecommerce"), demo={"estado": "a_confirmar", "tipo": "ecommerce"})
    llm, notifier = FakeLLM("ecommerce"), FakeNotifier()
    demos.construir_confirmado(l.pk, llm=llm, notifier=notifier)
    l.refresh_from_db()
    assert l.demo["estado"] == "lista" and l.demo["tipo"] == "ecommerce"
    assert llm.calls[0][1].startswith("tienda online")
    assert notifier.sent and notifier.sent[-1].media


def test_construir_confirmado_no_repite_si_no_esta_a_confirmar(db):
    l = lead(db, dossier=dossier("landing"), demo={"estado": "lista"})
    llm = FakeLLM()
    demos.construir_confirmado(l.pk, llm=llm, notifier=FakeNotifier())
    assert llm.calls == []


def test_bot_whatsapp_arma_el_chat_escapado(db):
    l = lead(db)
    demos.procesar(l, FakeLLM("bot_whatsapp"))
    html = demos.ruta_demo(l).read_text()
    assert l.demo["tipo"] == "bot_whatsapp" and "Hola &lt;b&gt;" in html and "Demo de Estudio Baretta" in html


def test_ninguno_solo_dossier(db):
    l = lead(db)
    llm = FakeLLM("ninguno")
    demos.procesar(l, llm)
    assert l.demo == {"estado": "no_aplica"} and len(llm.calls) == 1


def test_demo_invalida_queda_como_error(db):
    l = lead(db)
    demos.procesar(l, FakeLLM(landing_error=dz.DemoInvalida("trae iframe")))
    assert l.demo["estado"] == "error" and "iframe" in l.demo["error"]
    assert "La demo falló" in demos.aviso(l)[0]


def test_dossier_invalido_queda_marcado_y_no_arma_demo(db):
    l = lead(db)
    llm = FakeLLM(dossier_error=dz.DossierInvalido("sin <dossier>"))
    demos.procesar(l, llm)
    assert "error" in l.dossier and l.demo == {}
    assert demos.candidatos() == []  # no se vuelve a intentar sola


def test_correr_semana_respeta_cantidad_y_avisa(db, settings):
    settings.DEMOS_POR_SEMANA = 2
    for i in range(3):
        lead(db, f"L{i}", 90 - i)
    notifier = FakeNotifier()
    out = demos.correr_semana(llm=FakeLLM(), notifier=notifier)
    assert len(out["procesados"]) == 2 and out["cortado"] is None
    assert len([m for m in notifier.sent if not m.media]) == 2


def test_correr_semana_corta_por_el_tope_de_demos(db, settings):
    settings.DEMOS_TOPE_MENSUAL_USD = 1
    costs.track("anthropic:sonnet", "demo_landing", Decimal("0.5"))
    lead(db)
    out = demos.correr_semana(llm=FakeLLM(), notifier=FakeNotifier())
    assert out["cortado"] == "tope_demos" and out["procesados"] == []


def test_correr_semana_corta_sin_presupuesto_general(db):
    lead(db)
    out = demos.correr_semana(llm=FakeLLM(dossier_error=BudgetExceeded("no")), notifier=FakeNotifier())
    assert out["cortado"] == "presupuesto"


def test_correr_semana_apagado(db, settings):
    settings.DEMOS_ACTIVO = False
    lead(db)
    assert demos.correr_semana(llm=FakeLLM())["cortado"] == "apagado"


def test_tarea_construir_demo_sin_tope_avisa(db, settings):
    settings.DEMOS_TOPE_MENSUAL_USD = 0
    out = tasks.construir_demo(1)
    assert out == {"skipped": "tope_demos"}
