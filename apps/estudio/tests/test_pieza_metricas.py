import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from apps.estudio.models import PiezaContenido


def _pieza(**kw):
    return PiezaContenido.objects.create(idea="x", **kw)


@pytest.mark.django_db
def test_puntaje_sin_metricas_es_none():
    assert _pieza().puntaje() is None


@pytest.mark.django_db
def test_puntaje_sin_alcance_es_bruto():
    p = _pieza(likes=10, comentarios=2, guardados=3, compartidos=1, consultas=1)
    assert p.puntaje() == 10 + 4 + 9 + 3 + 5


@pytest.mark.django_db
def test_puntaje_con_alcance_se_normaliza_por_cien():
    p = _pieza(likes=10, guardados=10, alcance=200)
    assert p.puntaje() == pytest.approx(20.0)


@pytest.mark.django_db
def test_puntaje_alcance_cero_no_divide():
    assert _pieza(likes=5, alcance=0).puntaje() == 5


@pytest.mark.django_db
def test_campos_nuevos_y_defaults():
    p = _pieza()
    p.refresh_from_db()
    for c in (*PiezaContenido.METRICAS, "metricas_actualizadas", "clave_catalogo"):
        assert getattr(p, c) is None
    assert p.tema == ""
    assert PiezaContenido.Formato.HISTORIA == "historia"
    assert PiezaContenido._meta.get_field("tema").max_length == 40


@pytest.mark.django_db
def test_migracion_0002_aplicada():
    aplicadas = MigrationExecutor(connection).loader.applied_migrations
    assert ("estudio", "0002_metricas_catalogo_piezas") in aplicadas
