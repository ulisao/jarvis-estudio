from decimal import Decimal

import pytest
from freezegun import freeze_time

from apps.consultas.models import Consulta
from apps.consultas.tasks import CONCEPTO_PLAN, procesar_consulta
from core import costs
from core.contracts.types import WorkPlan

pytestmark = pytest.mark.django_db


def crear(**kw):
    datos = dict(nombre="Ana", negocio="Sol", necesidad="web", detalle="Quiero web", contacto="123")
    datos.update(kw)
    return Consulta.objects.create(**datos)


def test_flujo_feliz(notifier, llm, writer):
    llm.work_plans = [WorkPlan(markdown="# Plan\nhola", titulo="Plan — Sol — web", usd=0.0421)]
    c = crear()
    procesar_consulta(c.id)
    c.refresh_from_db()
    assert c.estado == "plan_listo"
    assert c.plan_url == "https://notion.so/fake-1"
    assert c.plan_usd == Decimal("0.0421")
    assert writer.published[0]["titulo"] == "Plan — Sol — web"
    assert writer.published[0]["markdown"] == "# Plan\nhola"
    props = writer.published[0]["propiedades"]
    assert props["Nombre"] == "Ana" and props["Necesidad"] == "web"
    primero, segundo = notifier.sent
    assert "📩 Consulta nueva de la web" in primero.text
    assert "Ana" in primero.text and "Sol" in primero.text and "123" in primero.text
    assert "https://notion.so/fake-1" in segundo.text
    assert "0.04" in segundo.text


def test_plan_truncado_avisa_plan_incompleto_y_estado_incompleto(notifier, llm, writer):
    llm.work_plans = [WorkPlan(markdown="# Plan\ncortado", titulo="Plan — Sol — web", usd=0.17, truncado=True)]
    c = crear()
    procesar_consulta(c.id)
    c.refresh_from_db()
    assert c.estado == "plan_listo" and c.plan_url == "https://notion.so/fake-1"
    assert writer.published[0]["propiedades"]["Estado"] == "incompleto"
    ultimo = notifier.sent[-1].text
    assert "⚠️ plan incompleto" in ultimo and "✅ Plan listo" not in ultimo
    assert "https://notion.so/fake-1" in ultimo and "Plan — Sol — web" in ultimo


def test_plan_completo_sigue_con_estado_nuevo_y_sin_aviso_de_incompleto(notifier, llm, writer):
    c = crear()
    procesar_consulta(c.id)
    assert writer.published[0]["propiedades"]["Estado"] == "nuevo"
    assert "incompleto" not in notifier.sent[-1].text


def test_idempotente(notifier, llm, writer):
    c = crear()
    procesar_consulta(c.id)
    procesar_consulta(c.id)
    assert len(writer.published) == 1
    assert len(notifier.sent) == 2
    assert [m for m, _ in llm.calls].count("generate_work_plan") == 1


def test_regenerar_no_reavisa_la_consulta_y_publica_de_nuevo(notifier, llm, writer):
    c = crear()
    procesar_consulta(c.id)
    procesar_consulta(c.id, regenerar=True)
    c.refresh_from_db()
    assert len(writer.published) == 2
    assert c.plan_url == "https://notion.so/fake-2"
    assert sum("Consulta nueva" in m.text for m in notifier.sent) == 1


def test_regenerar_conserva_contactada(notifier, llm, writer):
    c = crear(estado="contactada")
    procesar_consulta(c.id, regenerar=True)
    c.refresh_from_db()
    assert c.estado == "contactada"
    assert c.plan_url


def test_sin_presupuesto(notifier, llm, writer):
    llm.work_plan_budget_exceeded = True
    c = crear()
    procesar_consulta(c.id)
    c.refresh_from_db()
    assert c.estado == "plan_fallido"
    assert "presupuesto" in c.plan_error.lower()
    assert writer.published == []
    assert "presupuesto" in notifier.sent[-1].text.lower()


def test_error_del_writer(notifier, llm, writer):
    def boom(*a, **k):
        raise RuntimeError("notion caído")

    writer.publish = boom
    c = crear()
    procesar_consulta(c.id)
    c.refresh_from_db()
    assert c.estado == "plan_fallido"
    assert "notion caído" in c.plan_error
    assert len(notifier.sent) == 2


def test_error_del_notifier_no_frena_el_plan(llm, writer):
    from core.contracts import registry
    from core.contracts.fakes import FakeNotifier

    class Roto(FakeNotifier):
        def send(self, text, buttons=None):
            raise RuntimeError("telegram caído")

    with registry.override("notifier", Roto()):
        c = crear()
        procesar_consulta(c.id)
    c.refresh_from_db()
    assert c.estado == "plan_listo"


def test_tope_diario(notifier, llm, writer, settings):
    settings.PLANES_MAX_POR_DIA = 2
    with freeze_time("2026-10-21 15:00:00"):
        for _ in range(2):
            procesar_consulta(crear().id)
        c = crear()
        procesar_consulta(c.id)
    c.refresh_from_db()
    assert c.estado == "plan_fallido"
    assert "tope" in c.plan_error.lower()
    assert len(writer.published) == 2
    assert "tope diario" in notifier.sent[-1].text.lower()
    assert [m for m, _ in llm.calls].count("generate_work_plan") == 2


def test_tope_diario_usa_dia_local_y_se_reinicia(notifier, llm, writer, settings):
    settings.PLANES_MAX_POR_DIA = 1
    # 23:30 en Córdoba (UTC-3) = 02:30 UTC del día siguiente
    with freeze_time("2026-10-22 02:30:00"):
        procesar_consulta(crear().id)
        bloqueada = crear()
        procesar_consulta(bloqueada.id)
    bloqueada.refresh_from_db()
    assert bloqueada.estado == "plan_fallido"
    # 01:00 local del 22 (04:00 UTC): día nuevo
    with freeze_time("2026-10-22 04:00:00"):
        c = crear()
        procesar_consulta(c.id)
    c.refresh_from_db()
    assert c.estado == "plan_listo"


def test_las_fallas_despues_de_pagar_cuentan_para_el_tope(notifier, llm, writer, settings):
    # Sonnet ya cobró aunque Notion falle: 5 consultas con el writer roto y tope 2 = 2 llamadas.
    settings.PLANES_MAX_POR_DIA = 2

    def boom(*a, **k):
        raise RuntimeError("notion caído")

    writer.publish = boom
    with freeze_time("2026-10-21 15:00:00"):
        for _ in range(5):
            procesar_consulta(crear().id)
    assert [m for m, _ in llm.calls].count("generate_work_plan") == 2
    assert Consulta.objects.filter(plan_error__icontains="tope").count() == 3


def test_el_contador_del_dia_arranca_de_lo_ya_pagado(notifier, llm, writer, settings):
    # Redis reiniciado (cache vacía): los planes ya cobrados hoy siguen contando.
    settings.PLANES_MAX_POR_DIA = 2
    with freeze_time("2026-10-21 15:00:00"):
        for _ in range(2):
            costs.track("anthropic:sonnet", CONCEPTO_PLAN, "0.10")
        c = crear()
        procesar_consulta(c.id)
    c.refresh_from_db()
    assert c.estado == "plan_fallido" and "tope" in c.plan_error.lower()
    assert [m for m, _ in llm.calls].count("generate_work_plan") == 0


def test_aviso_de_tope_diario_una_sola_vez_por_dia(notifier, llm, writer, settings):
    settings.PLANES_MAX_POR_DIA = 1
    with freeze_time("2026-10-21 15:00:00"):
        for _ in range(4):
            procesar_consulta(crear().id)
    textos = [m.text.lower() for m in notifier.sent]
    assert sum("tope diario" in t for t in textos) == 1
    assert sum("consulta nueva" in t for t in textos) == 4  # cada consulta se avisa igual
    assert Consulta.objects.filter(estado="plan_fallido", plan_error__icontains="tope").count() == 3


def test_regenerar_con_tope_siempre_avisa(notifier, llm, writer, settings):
    settings.PLANES_MAX_POR_DIA = 1
    with freeze_time("2026-10-21 15:00:00"):
        c = crear()
        procesar_consulta(c.id)
        procesar_consulta(c.id, regenerar=True)
        procesar_consulta(c.id, regenerar=True)
    assert sum("tope diario" in m.text.lower() for m in notifier.sent) == 2


def test_tope_mensual_de_planes(notifier, llm, writer, settings):
    settings.PLANES_TOPE_MENSUAL_USD = 3
    with freeze_time("2026-10-21 15:00:00"):
        costs.track("anthropic:sonnet", CONCEPTO_PLAN, "2.50")
        costs.track("anthropic:sonnet", CONCEPTO_PLAN, "0.50")
        costs.track("anthropic:sonnet", "landing_html", "4")  # otro concepto: no cuenta
        c = crear()
        procesar_consulta(c.id)
    c.refresh_from_db()
    assert c.estado == "plan_fallido" and "mensual" in c.plan_error.lower()
    assert [m for m, _ in llm.calls].count("generate_work_plan") == 0
    assert "tope mensual" in notifier.sent[-1].text.lower()


def test_tope_mensual_mira_solo_el_mes_y_el_concepto(notifier, llm, writer, settings):
    settings.PLANES_TOPE_MENSUAL_USD = 3
    with freeze_time("2026-09-20 15:00:00"):
        costs.track("anthropic:sonnet", CONCEPTO_PLAN, "5")  # septiembre
    with freeze_time("2026-10-21 15:00:00"):
        costs.track("anthropic:sonnet", "landing_html", "4")
        c = crear()
        procesar_consulta(c.id)
    c.refresh_from_db()
    assert c.estado == "plan_listo"


def test_aviso_de_tope_mensual_una_sola_vez_por_dia(notifier, llm, writer, settings):
    settings.PLANES_TOPE_MENSUAL_USD = 1
    with freeze_time("2026-10-21 15:00:00"):
        costs.track("anthropic:sonnet", CONCEPTO_PLAN, "1")
        for _ in range(3):
            procesar_consulta(crear().id)
    assert sum("tope mensual" in m.text.lower() for m in notifier.sent) == 1


def test_plan_para_revisar_avisa_en_telegram(notifier, llm, writer):
    llm.work_plans = [WorkPlan(markdown="# Plan\n\n> ⚠️ Revisar", titulo="Plan — Sol — web", usd=0.1, revisar=True)]
    procesar_consulta(crear().id)
    ultimo = notifier.sent[-1].text
    assert "✅ Plan listo" in ultimo
    assert "revisá los prompts antes de copiarlos" in ultimo.lower()


def test_plan_normal_no_pide_revisar(notifier, llm, writer):
    procesar_consulta(crear().id)
    assert "revis" not in notifier.sent[-1].text.lower()


def test_anonimiza_las_consultas_viejas(settings):
    from datetime import timedelta

    from django.utils import timezone

    from apps.consultas.tasks import anonimizar_consultas_viejas

    settings.CONSULTAS_RETENCION_DIAS = 365
    vieja = crear(contacto="+54 9 3472 555555", horario="tardes", instagram="ana.sol")
    Consulta.objects.filter(pk=vieja.pk).update(recibida=timezone.now() - timedelta(days=400), ip_hash="abc")
    nueva = crear()
    assert anonimizar_consultas_viejas() == 1
    vieja.refresh_from_db(), nueva.refresh_from_db()
    assert (vieja.nombre, vieja.contacto, vieja.detalle, vieja.horario, vieja.instagram, vieja.ip_hash) == (
        "(anonimizada)", "", "", "", "", ""
    )
    assert vieja.negocio == "Sol" and vieja.necesidad == "web"  # lo del negocio queda para estadísticas
    assert nueva.nombre == "Ana" and nueva.contacto == "123"
    assert anonimizar_consultas_viejas() == 0  # ya anonimizada


def test_retencion_en_cero_no_borra_nada(settings):
    from datetime import timedelta

    from django.utils import timezone

    from apps.consultas.tasks import anonimizar_consultas_viejas

    settings.CONSULTAS_RETENCION_DIAS = 0
    c = crear()
    Consulta.objects.filter(pk=c.pk).update(recibida=timezone.now() - timedelta(days=4000))
    assert anonimizar_consultas_viejas() == 0
    c.refresh_from_db()
    assert c.nombre == "Ana"


def test_la_anonimizacion_esta_en_beat(settings):
    entry = settings.CELERY_BEAT_SCHEDULE["anonimizar_consultas"]
    assert entry["task"] == "apps.consultas.tasks.anonimizar_consultas_viejas"


def test_una_consulta_tomada_por_otro_worker_no_se_procesa_de_nuevo(notifier, llm, writer):
    # Reentrega de la misma tarea (o dos workers): el reclamo NUEVA -> PROCESANDO es atómico.
    c = crear(estado="procesando")
    procesar_consulta(c.id)
    assert notifier.sent == [] and llm.calls == [] and writer.published == []


def test_el_plan_pagado_queda_guardado_aunque_falle_la_publicacion(notifier, llm, writer):
    llm.work_plans = [WorkPlan(markdown="# Plan\n\nCaro", titulo="Plan — Sol — web", usd=0.31)]

    def boom(*a, **k):
        raise RuntimeError("notion caído")

    writer.publish = boom
    c = crear()
    procesar_consulta(c.id)
    c.refresh_from_db()
    assert c.estado == "plan_fallido" and c.procesando_desde is None
    assert c.plan_markdown == "# Plan\n\nCaro" and c.plan_titulo == "Plan — Sol — web"
    assert c.plan_usd == Decimal("0.31")


def test_publicar_el_plan_guardado_no_vuelve_a_pagar(notifier, llm, writer):
    c = crear(estado="plan_fallido", plan_markdown="# Plan\n\nGuardado", plan_titulo="Plan — Sol — web")
    procesar_consulta(c.id, regenerar=True, publicar_guardado=True)
    c.refresh_from_db()
    assert llm.calls == []
    assert writer.published[0]["markdown"] == "# Plan\n\nGuardado"
    assert c.estado == "plan_listo" and c.plan_url == "https://notion.so/fake-1"


def test_reencola_las_consultas_trabadas_sin_volver_a_avisarlas(notifier, llm, writer):
    from datetime import timedelta

    from django.utils import timezone

    from apps.consultas.tasks import reencolar_consultas_trabadas

    trabada = crear(estado="procesando")
    Consulta.objects.filter(pk=trabada.pk).update(procesando_desde=timezone.now() - timedelta(minutes=40))
    reciente = crear(estado="procesando")
    Consulta.objects.filter(pk=reciente.pk).update(procesando_desde=timezone.now() - timedelta(minutes=5))
    assert reencolar_consultas_trabadas() == 1  # eager: se procesa en el acto
    trabada.refresh_from_db(), reciente.refresh_from_db()
    assert trabada.estado == "plan_listo" and trabada.intentos == 1
    assert reciente.estado == "procesando"
    assert not any("Consulta nueva" in m.text for m in notifier.sent)


def test_una_consulta_que_se_traba_dos_veces_queda_fallida_y_avisa(notifier, llm, writer):
    from datetime import timedelta

    from django.utils import timezone

    from apps.consultas.tasks import reencolar_consultas_trabadas

    c = crear(estado="procesando", intentos=2)
    Consulta.objects.filter(pk=c.pk).update(procesando_desde=timezone.now() - timedelta(hours=2))
    assert reencolar_consultas_trabadas() == 0
    c.refresh_from_db()
    assert c.estado == "plan_fallido" and "trabó" in c.plan_error
    assert llm.calls == [] and "se trabó" in notifier.sent[-1].text


def test_el_reencolado_esta_en_beat(settings):
    entry = settings.CELERY_BEAT_SCHEDULE["reencolar_consultas"]
    assert entry["task"] == "apps.consultas.tasks.reencolar_consultas_trabadas"


class FallaPasajera:
    """LLM que falla `veces` veces con un error pasajero y después responde."""

    def __init__(self, llm, veces):
        self.llm, self.veces = llm, veces

    def generate_work_plan(self, consulta):
        from core.contracts.ports import LLMUnavailable

        if self.veces:
            self.veces -= 1
            raise LLMUnavailable("Anthropic sobrecargado")
        return self.llm.generate_work_plan(consulta)


def test_un_error_pasajero_reintenta_en_vez_de_fallar(notifier, llm, writer):
    from core.contracts import registry

    c = crear()
    with registry.override("llm_client", FallaPasajera(llm, 1)):
        procesar_consulta.apply(args=[c.id], throw=False)  # como el worker
    c.refresh_from_db()
    assert c.estado == "plan_listo" and c.plan_url
    assert sum("Consulta nueva" in m.text for m in notifier.sent) == 1


def test_si_sigue_sin_responder_queda_fallida(notifier, llm, writer):
    from apps.consultas.tasks import REINTENTOS_MAX
    from core.contracts import registry

    # El último reintento (como lo encola el anterior: regenerar=True), ya sin reintentos.
    c = crear(estado="procesando")
    with registry.override("llm_client", FallaPasajera(llm, 10)):
        procesar_consulta.apply(args=[c.id], kwargs={"regenerar": True}, retries=REINTENTOS_MAX, throw=False)
    c.refresh_from_db()
    assert c.estado == "plan_fallido" and "LLMUnavailable" in c.plan_error
    assert "Anthropic no responde (lo intenté 4 veces)" in notifier.sent[-1].text


def test_concepto_del_plan_es_el_que_registra_llm():
    from apps.llm.workplan import WORK_PLAN_CONCEPTO

    assert CONCEPTO_PLAN == WORK_PLAN_CONCEPTO


def test_texto_del_cliente_se_escapa_en_telegram(notifier, llm, writer):
    c = crear(nombre="*Ana*", negocio="[click](http://evil)", detalle="_x_ `code`\nlinea 2")
    procesar_consulta(c.id)
    texto = notifier.sent[0].text
    assert "\\*Ana\\*" in texto
    assert "\\[click]" in texto
    assert "\\_x\\_ \\`code\\`" in texto
    assert "*Ana*" not in texto.replace("\\*", "")


def test_titulo_del_plan_se_escapa(notifier, llm, writer):
    llm.work_plans = [WorkPlan(markdown="m", titulo="Plan *x*", usd=0.0)]
    procesar_consulta(crear().id)
    assert "Plan \\*x\\*" in notifier.sent[-1].text


def test_detalle_largo_se_recorta_en_el_aviso(notifier, llm, writer):
    procesar_consulta(crear(detalle="d" * 2000).id)
    assert len(notifier.sent[0].text) < 1500


def test_consulta_inexistente(notifier, llm, writer):
    assert procesar_consulta(999) is None
    assert notifier.sent == []


def test_instagram_en_aviso_propiedades_y_consulta_al_llm(notifier, llm, writer):
    c = crear(instagram="foo_bar.x")
    procesar_consulta(c.id)
    assert "Instagram: https://instagram.com/foo\\_bar.x" in notifier.sent[0].text
    assert writer.published[0]["propiedades"]["Instagram"] == "https://instagram.com/foo_bar.x"
    assert llm.calls[0][1]["consulta"]["instagram"] == "foo_bar.x"


def test_sin_instagram_no_hay_linea_ni_propiedad_con_valor(notifier, llm, writer):
    procesar_consulta(crear().id)
    assert "Instagram" not in notifier.sent[0].text
    assert writer.published[0]["propiedades"]["Instagram"] == ""
    assert llm.calls[0][1]["consulta"]["instagram"] == ""


PLAN_CON_ETAPAS = """# Plan
## Etapas

### Etapa 1 — Landing

- **Estimación:** 6–10 h

### Etapa 2 — Bot de WhatsApp

- **Estimación:** 12 h

## Riesgos
nada
"""


def test_plan_listo_arma_presupuesto_borrador_con_precios(notifier, llm, writer, settings):
    settings.PRESUPUESTO_PRECIO_HORA_ARS = "25000"
    llm.work_plans = [WorkPlan(markdown=PLAN_CON_ETAPAS, titulo="Plan — Sol — web", usd=0.04)]
    c = crear()
    procesar_consulta(c.id)
    p = c.presupuestos.get()
    precios = [i.precio_unitario for i in p.items.order_by("id")]
    assert precios == [Decimal("200000"), Decimal("300000")]  # 8 h y 12 h × 25.000
    assert p.estado == "borrador" and "25.000" in p.notas
    assert "Presupuesto borrador" in notifier.sent[-1].text and "500.000" in notifier.sent[-1].text
    procesar_consulta(c.id, regenerar=True)  # regenerar no duplica
    assert c.presupuestos.count() == 1
