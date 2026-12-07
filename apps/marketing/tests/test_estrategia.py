"""estrategia.py: no repetir (S2), ranking 70/30 y antisaturación (S4)."""

from datetime import date, datetime, timedelta, timezone

import pytest
from django.core.management import call_command

from apps.estudio.models import PiezaContenido as P
from apps.marketing import estrategia
from apps.marketing.contexto import piezas_existentes

from .conftest import crear_pieza

pytestmark = pytest.mark.django_db


def idea(texto, tema="tema", **kw):
    d = dict(idea=texto, pilar="educacion", formato="carrusel", objetivo="utilidad", tema=tema, por_que="porque")
    d.update(kw)
    return d


# --- similitud --------------------------------------------------------------------


def test_umbral_documentado():
    assert 0.5 < estrategia.UMBRAL_SIMILITUD < 1


def test_similitud_ignora_acentos_mayusculas_y_signos():
    s = estrategia.similitud("¿Qué es Estudio Baretta y quién está detrás?", "Tema", "que es estudio baretta y quien esta detras", "tema")
    assert s == pytest.approx(1.0)
    assert estrategia.similitud("Cómo cobrar con Mercado Pago", "cobros", "Un día armando un bot de turnos", "bot") < 0.3


def test_casi_duplicado_de_titulo_del_catalogo_se_rechaza_y_distinto_se_acepta():
    from .semillas import sembrar_piezas

    sembrar_piezas()
    base = P.objects.exclude(clave_catalogo=None).order_by("-id").first()
    clon = idea(base.idea.upper() + " hoy", tema=base.tema)
    distinta = idea("Cómo preparar fotos de productos para una tienda online", tema="fotos de productos")
    aceptadas, descartadas = estrategia.filtrar_ideas([clon, distinta], cantidad=5)
    assert aceptadas == [distinta]
    assert descartadas[0][0] == clon and "parecida" in descartadas[0][1]


def test_idea_parecida_a_otra_del_mismo_lote():
    a = idea("Tres señales de que tu web necesita un rediseño", tema="rediseno")
    b = idea("3 señales de que tu web necesita un rediseño ya", tema="rediseno-2")
    c = idea("Qué automatizar primero en un local gastronómico", tema="gastronomia")
    aceptadas, descartadas = estrategia.filtrar_ideas([a, b, c], cantidad=5)
    assert aceptadas == [a, c]
    assert descartadas[0][0] == b and "lote" in descartadas[0][1]


def test_filtrar_respeta_cantidad():
    ideas = [
        idea("Cómo medir cuánto tardás en responder consultas", tema="a"),
        idea("Qué datos pedir antes de hacer una tienda online", tema="b"),
        idea("Un día de trabajo armando un bot para turnos", tema="c"),
    ]
    aceptadas, _ = estrategia.filtrar_ideas(ideas, cantidad=2)
    assert len(aceptadas) == 2


def test_parecidas_excluye_la_propia_y_ordena():
    base = crear_pieza("Tres señales de que tu web necesita un rediseño", tema="rediseno")
    cerca = crear_pieza("3 señales de que tu web necesita un rediseño", tema="rediseno")
    crear_pieza("Cómo cobrar con Mercado Pago en tu tienda", tema="cobros")
    res = estrategia.parecidas(base)
    assert [p.id for p, _ in res] == [cerca.id]
    assert res[0][1] >= estrategia.UMBRAL_SIMILITUD


def test_piezas_existentes_compactas_excluyen_actual_y_topean():
    for n in range(85):
        crear_pieza(f"idea {n}", tema=f"t{n}", formato="carrusel")
    actual = crear_pieza("actual")
    res = piezas_existentes(excluir_id=actual.id)
    assert len(res) == 80
    assert set(res[0]) == {"idea", "tema", "formato"}
    assert all(r["idea"] != "actual" for r in res)
    assert res[0]["idea"] == "idea 84"  # las más recientes primero


# --- ranking ----------------------------------------------------------------------


def publicada(fecha, **kw):
    kw.setdefault("estado", "publicado")
    return crear_pieza(f"p {fecha} {kw.get('likes')} {kw.get('guardados')}", fecha=fecha, **kw)


def test_ranking_promedia_por_pilar_formato_y_objetivo():
    publicada(date(2026, 1, 5), pilar="educacion", formato="historia", objetivo="utilidad", likes=10)  # 10
    publicada(date(2026, 1, 6), pilar="educacion", formato="carrusel", objetivo="utilidad", likes=30)  # 30
    publicada(date(2026, 1, 7), pilar="persona", formato="historia", objetivo="confianza", guardados=10)  # 30
    publicada(date(2026, 1, 8), pilar="persona", formato="historia", objetivo="confianza")  # sin métricas
    publicada(date(2026, 1, 9), pilar="persona", formato="historia", estado="idea", likes=999)  # no cuenta
    r = estrategia.ranking()
    assert r["pilar"]["educacion"] == {"promedio": 20.0, "cantidad": 2}
    assert r["pilar"]["persona"] == {"promedio": 30.0, "cantidad": 1}
    assert r["formato"]["historia"] == {"promedio": 20.0, "cantidad": 2}
    assert r["formato"]["carrusel"] == {"promedio": 30.0, "cantidad": 1}
    assert r["objetivo"]["utilidad"] == {"promedio": 20.0, "cantidad": 2}
    assert r["objetivo"]["confianza"] == {"promedio": 30.0, "cantidad": 1}


def test_ranking_incluye_programadas_con_metricas_y_vacio_sin_datos():
    assert estrategia.ranking() == {"pilar": {}, "formato": {}, "objetivo": {}}
    publicada(date(2026, 1, 5), estado="programado", pilar="confianza", comentarios=5)
    assert estrategia.ranking()["pilar"]["confianza"] == {"promedio": 10.0, "cantidad": 1}


# --- datos suficientes y mix ------------------------------------------------------


def test_datos_insuficientes_hasta_8_semanas():
    assert estrategia.datos_suficientes() is False
    publicada(date(2026, 1, 5), likes=10)
    assert estrategia.datos_suficientes() is False
    publicada(date(2026, 3, 1), likes=5)  # 55 días: falta un día
    assert estrategia.datos_suficientes() is False
    publicada(date(2026, 3, 2), likes=5)  # 56 días = 8 semanas
    assert estrategia.datos_suficientes() is True


def test_datos_suficientes_ignora_piezas_sin_metricas():
    publicada(date(2026, 1, 5), likes=10)
    publicada(date(2026, 6, 5))  # sin métricas
    assert estrategia.datos_suficientes() is False


def test_datos_suficientes_usa_metricas_actualizadas_si_no_hay_fecha():
    crear_pieza("a", estado="publicado", likes=1, metricas_actualizadas=datetime(2026, 1, 1, tzinfo=timezone.utc))
    b = crear_pieza("b", estado="publicado", likes=1, metricas_actualizadas=datetime(2026, 3, 1, tzinfo=timezone.utc))
    assert estrategia.datos_suficientes() is True
    b.delete()
    assert estrategia.datos_suficientes() is False


def test_mix_equilibrado_antes_de_8_semanas():
    assert estrategia.mix(5) == {"explotar": 0, "explorar": 5}


@pytest.mark.parametrize(
    "cantidad,explotar,explorar",
    [(0, 0, 0), (1, 1, 0), (2, 1, 1), (3, 2, 1), (4, 3, 1), (5, 3, 2), (10, 7, 3)],
)
def test_mix_70_30_con_datos(cantidad, explotar, explorar):
    publicada(date(2026, 1, 5), likes=10)
    publicada(date(2026, 3, 5), likes=10)
    # Redondeo: explorar = 0,3 × n redondeado hacia arriba en .5, mínimo 1 si n ≥ 2; el resto explota.
    assert estrategia.mix(cantidad) == {"explotar": explotar, "explorar": explorar}


def test_menos_usados_rota_hacia_lo_poco_usado():
    crear_pieza("a", pilar="educacion", formato="carrusel")
    crear_pieza("b", pilar="educacion", formato="carrusel")
    crear_pieza("c", pilar="demostracion", formato="carrusel")
    m = estrategia.menos_usados()
    assert m["pilares"][0] in ("persona", "confianza") and m["pilares"][-1] == "educacion"
    assert m["formatos"][0] == "historia" and m["formatos"][-1] == "carrusel"


# --- antisaturación ---------------------------------------------------------------


def test_temas_recientes_son_los_de_las_ultimas_n_por_fecha():
    for n in range(10):
        crear_pieza(f"p{n}", tema=f"t{n}", fecha=date(2026, 1, 1) + timedelta(days=n))
    crear_pieza("sin fecha", tema="banco")
    assert estrategia.TEMAS_RECIENTES == 6
    assert estrategia.temas_recientes() == ["t9", "t8", "t7", "t6", "t5", "t4"]


def test_no_mas_de_dos_consecutivos_del_mismo_tema():
    crear_pieza("a1 distinta", tema="Precios", fecha=date(2026, 1, 1))
    crear_pieza("a2 otra cosa", tema="precios", fecha=date(2026, 1, 2))
    mala = idea("Cuánto cuesta una web y de qué depende", tema="PRECIOS")
    buena = idea("Cómo preparar el contenido antes de hacer la web", tema="contenido")
    aceptadas, descartadas = estrategia.filtrar_ideas([mala, buena], cantidad=5)
    assert aceptadas == [buena]
    assert "consecutiv" in descartadas[0][1]


def test_dos_consecutivos_distintos_o_uno_solo_pasa():
    crear_pieza("a1", tema="precios", fecha=date(2026, 1, 1))
    crear_pieza("a2", tema="otro", fecha=date(2026, 1, 2))
    crear_pieza("a3 distinta idea", tema="precios", fecha=date(2026, 1, 3))
    ok = idea("Cuánto cuesta una web y de qué depende", tema="precios")
    assert estrategia.filtrar_ideas([ok], cantidad=5)[0] == [ok]


def test_antisaturacion_cuenta_las_ideas_aceptadas_del_lote():
    crear_pieza("a1", tema="x", fecha=date(2026, 1, 1))
    a = idea("Primera idea sobre pagos con tarjeta en tu tienda", tema="pagos")
    b = idea("Segunda mirada a cómo conectar Mercado Pago al sitio", tema="pagos")
    c = idea("Tercera propuesta: errores comunes al cobrar cuotas", tema="pagos")
    aceptadas, descartadas = estrategia.filtrar_ideas([a, b, c], cantidad=5)
    assert aceptadas == [a, b] and "consecutiv" in descartadas[0][1]


# --- mix 70/30 aplicado en el código ------------------------------------------------


def _con_datos_suficientes():
    """Top: pilar educacion / formato carrusel (puntaje alto). Peor: pilar persona / formato historia."""
    publicada(date(2026, 1, 5), likes=100, pilar="educacion", formato="carrusel")
    publicada(date(2026, 3, 5), likes=100, pilar="educacion", formato="carrusel")
    publicada(date(2026, 1, 6), likes=1, pilar="persona", formato="historia")
    publicada(date(2026, 3, 6), likes=1, pilar="persona", formato="historia")
    assert estrategia.datos_suficientes()


def _ideas_distintas(n, **kw):
    nombres = ["zanahoria cuantica", "balcon ruidoso", "tintero naranja", "puente de cristal", "ventilador lento"]
    return [idea(nombres[i], tema=f"tema-{nombres[i]}", **kw) for i in range(n)]


def test_con_datos_las_ideas_del_peor_grupo_se_topean_en_explorar():
    _con_datos_suficientes()
    ideas = _ideas_distintas(5, pilar="persona", formato="historia")
    aceptadas, descartadas = estrategia.filtrar_ideas(ideas, 5)
    assert len(aceptadas) == estrategia.mix(5)["explorar"] == 2
    assert len(descartadas) == 3


def test_con_datos_las_ideas_del_mejor_grupo_se_topean_en_explotar():
    _con_datos_suficientes()
    ideas = _ideas_distintas(5, pilar="educacion", formato="carrusel")
    aceptadas, _ = estrategia.filtrar_ideas(ideas, 5)
    assert len(aceptadas) == estrategia.mix(5)["explotar"] == 3


def test_sin_datos_suficientes_no_hay_tope_por_grupo():
    ideas = _ideas_distintas(5, pilar="persona", formato="historia")
    aceptadas, _ = estrategia.filtrar_ideas(ideas, 5)
    assert len(aceptadas) == 5
