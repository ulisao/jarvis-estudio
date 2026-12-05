"""T5/S4: `resumen_hoy` por sección, `cobros_pendientes` y el vínculo cliente ↔ proyecto/movimiento."""

from datetime import date, datetime, time, timedelta, timezone as tz
from decimal import Decimal

import pytest
from freezegun import freeze_time

from apps.consultas.models import Consulta
from apps.estudio import hoy
from apps.estudio.models import Compromiso, Contacto, Movimiento, PiezaContenido, Proyecto, Tarea
from apps.leads.models import Lead

pytestmark = pytest.mark.django_db

# 2026-11-10 12:00 en Córdoba (UTC-3)
AHORA = datetime(2026, 11, 10, 15, 0, tzinfo=tz.utc)


def lead(nombre, status, **kw):
    obj = Lead.objects.create(nombre=nombre, status=status, **kw)
    return obj


def poner(obj, campo, valor):
    type(obj).objects.filter(pk=obj.pk).update(**{campo: valor})


def test_publicar_solo_programadas_de_hoy_con_estado_de_materiales():
    PiezaContenido.objects.create(idea="Otra fecha", estado="programado", fecha=date(2026, 11, 11))
    PiezaContenido.objects.create(idea="Borrador", estado="borrador", fecha=date(2026, 11, 10))
    PiezaContenido.objects.create(idea="Ya publicada", estado="publicado", fecha=date(2026, 11, 10))
    p = PiezaContenido.objects.create(
        idea="Carrusel", estado="programado", fecha=date(2026, 11, 10), hora=time(18, 30), caption="texto",
        enviada_telegram=AHORA,
    )
    vacia = PiezaContenido.objects.create(idea="Sin nada", estado="programado", fecha=date(2026, 11, 10))
    res = hoy.resumen_hoy(AHORA)["publicar"]
    assert [x["id"] for x in res] == [p.pk, vacia.pk]  # con hora primero... orden por hora (default 19:00 la segunda)
    assert res[0]["hora"] == time(18, 30)
    assert res[0]["tiene_caption"] is True and res[0]["enviada"] is True and res[0]["tiene_archivos"] is False
    assert res[1]["hora"] == hoy.hora_default() and res[1]["tiene_caption"] is False and res[1]["enviada"] is False
    assert res[0]["url"].endswith(f"/contenido/{p.pk}/")


def test_publicar_usa_el_dia_de_cordoba_no_utc():
    # 02:00 UTC del 11 = 23:00 del 10 en Córdoba: sigue siendo "hoy" el 10
    PiezaContenido.objects.create(idea="Hoy", estado="programado", fecha=date(2026, 11, 10))
    PiezaContenido.objects.create(idea="Mañana", estado="programado", fecha=date(2026, 11, 11))
    res = hoy.resumen_hoy(datetime(2026, 11, 11, 2, 0, tzinfo=tz.utc))["publicar"]
    assert [x["titulo"] for x in res] == ["Hoy"]


def test_responder_leads_que_esperan_accion_y_consultas_viejas_mas_antiguo_primero():
    esperando = lead("Contactar ya", "contactar")
    poner(esperando, "updated_at", AHORA - timedelta(days=3))
    vencido = lead("Más tarde vencido", "mas_tarde", next_action_at=AHORA - timedelta(hours=1))
    poner(vencido, "updated_at", AHORA - timedelta(days=1))
    lead("Más tarde futuro", "mas_tarde", next_action_at=AHORA + timedelta(days=2))
    for st in ("nuevo", "sugerido", "contactado", "reunion", "cliente", "descartado"):
        lead(f"ignorado {st}", st)
    vieja = Consulta.objects.create(nombre="Ana", negocio="Kiosco", contacto="x", estado="nueva")
    poner(vieja, "recibida", AHORA - timedelta(hours=30))
    fallida = Consulta.objects.create(nombre="Beto", contacto="x", estado="plan_fallido")
    poner(fallida, "recibida", AHORA - timedelta(hours=5))
    fresca = Consulta.objects.create(nombre="Fresca", contacto="x", estado="nueva")
    poner(fresca, "recibida", AHORA - timedelta(minutes=30))
    for st in ("contactada", "descartada", "procesando"):
        c = Consulta.objects.create(nombre=f"ignorada {st}", contacto="x", estado=st)
        poner(c, "recibida", AHORA - timedelta(days=9))
    res = hoy.resumen_hoy(AHORA)["responder"]
    assert [(x["tipo"], x["titulo"]) for x in res] == [
        ("lead", "Contactar ya"), ("consulta", "Ana"), ("lead", "Más tarde vencido"), ("consulta", "Beto"),
    ]
    assert [x["edad_horas"] for x in res] == [72, 30, 24, 5]
    assert res[0]["url"].endswith(f"/leads/{esperando.pk}/")
    assert res[1]["url"].endswith(f"/consultas/{vieja.pk}/")


def test_tareas_vencidas_y_de_hoy_pero_no_otros_dias_ni_hechas():
    Tarea.objects.create(titulo="Vencida", fecha=date(2026, 11, 9))
    Tarea.objects.create(titulo="De hoy", fecha=date(2026, 11, 10), hora=time(9, 0))
    Tarea.objects.create(titulo="Mañana", fecha=date(2026, 11, 11))
    Tarea.objects.create(titulo="Sin fecha")
    Tarea.objects.create(titulo="Hecha", fecha=date(2026, 11, 10), estado="hecha")
    Compromiso.objects.create(titulo="23:30 hoy", inicio=datetime(2026, 11, 11, 2, 30, tzinfo=tz.utc))
    Compromiso.objects.create(titulo="00:30 mañana", inicio=datetime(2026, 11, 11, 3, 30, tzinfo=tz.utc))
    Compromiso.objects.create(titulo="Ayer", inicio=datetime(2026, 11, 9, 15, 0, tzinfo=tz.utc))
    res = hoy.resumen_hoy(AHORA)["tareas"]
    assert [(x["tipo"], x["titulo"], x["vencida"]) for x in res] == [
        ("tarea", "Vencida", True), ("tarea", "De hoy", False), ("compromiso", "23:30 hoy", False),
    ]


def test_cobrar_es_un_gancho_vacio_por_ahora():
    assert hoy.cobros_pendientes(AHORA) == []
    assert hoy.resumen_hoy(AHORA)["cobrar"] == []


def test_numeros_de_la_semana_y_del_mes():
    # semana = desde el lunes 9/11 00:00 Córdoba; el 8/11 es la semana anterior
    with freeze_time("2026-11-09 12:00"):
        lead("esta semana", "nuevo")
        Consulta.objects.create(nombre="c", contacto="x")
    with freeze_time("2026-11-08 12:00"):
        lead("semana pasada", "nuevo")
        Consulta.objects.create(nombre="c0", contacto="x")
    Movimiento.objects.create(concepto="a", tipo="ingreso", monto=Decimal("1000"), moneda="ARS", fecha=date(2026, 11, 2))
    Movimiento.objects.create(concepto="b", tipo="ingreso", monto=Decimal("50"), moneda="USD", fecha=date(2026, 11, 3))
    Movimiento.objects.create(concepto="g", tipo="gasto", monto=Decimal("300"), moneda="ARS", fecha=date(2026, 11, 3))
    Movimiento.objects.create(concepto="old", tipo="ingreso", monto=Decimal("9"), moneda="ARS", fecha=date(2026, 10, 31))
    n = hoy.resumen_hoy(AHORA)["numeros"]
    assert n["leads_semana"] == 1 and n["consultas_semana"] == 1
    assert n["ingresos_mes"] == {"ARS": Decimal("1000"), "USD": Decimal("50")}


def test_movimiento_hereda_cliente_del_proyecto():
    cli = Contacto.objects.create(nombre="Cliente")
    pro = Proyecto.objects.create(nombre="Web", cliente=cli)
    m = Movimiento.objects.create(concepto="Seña", tipo="ingreso", monto=1, fecha=date(2026, 11, 1), proyecto=pro)
    assert m.cliente == cli


def test_movimiento_respeta_cliente_explicito_y_sin_proyecto_queda_vacio():
    a, b = Contacto.objects.create(nombre="A"), Contacto.objects.create(nombre="B")
    pro = Proyecto.objects.create(nombre="Web", cliente=a)
    m = Movimiento.objects.create(concepto="x", tipo="ingreso", monto=1, fecha=date(2026, 11, 1), proyecto=pro, cliente=b)
    assert m.cliente == b
    assert Movimiento.objects.create(concepto="y", tipo="gasto", monto=1, fecha=date(2026, 11, 1)).cliente is None


def test_borrar_cliente_deja_proyecto_y_movimiento_sin_cliente():
    cli = Contacto.objects.create(nombre="Cliente")
    pro = Proyecto.objects.create(nombre="Web", cliente=cli)
    m = Movimiento.objects.create(concepto="Seña", tipo="ingreso", monto=1, fecha=date(2026, 11, 1), proyecto=pro)
    cli.delete()
    pro.refresh_from_db(); m.refresh_from_db()
    assert pro.cliente is None and m.cliente is None
