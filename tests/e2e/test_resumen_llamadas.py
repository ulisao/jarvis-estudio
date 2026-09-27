"""Planilla de las 20 llamadas reales (2.Q): el script de columnas automáticas y el CSV.

Solo datos sembrados en la DB de tests; nunca contra datos reales.
"""

import csv
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from freezegun import freeze_time

import resumen_llamadas as rl
from apps.voice.models import Call
from core import costs

pytestmark = pytest.mark.django_db

HERE = Path(__file__).parent


def _call(vid, seg, costo, *, dia=1, reportado=True, track=True, **kw):
    obj = Call.objects.create(
        vapi_call_id=vid,
        duracion_seg=seg,
        costo_usd=Decimal(costo),
        reportado=reportado,
        created_at=datetime(2026, 10, dia, 15, 0, tzinfo=timezone.utc),
        **kw,
    )
    if track and reportado:
        costs.track("vapi", "llamada", costo, vapi_call_id=vid, duracion_seg=seg)
    return obj


def test_planilla_csv_tiene_20_filas_y_las_columnas_del_script():
    with open(HERE / "planilla_llamadas_fase2.csv", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    assert rows[0] == rl.COLUMNAS
    assert [r[0] for r in rows[1:]] == [str(i) for i in range(1, 21)]
    assert all(len(r) == len(rl.COLUMNAS) for r in rows)


@freeze_time("2026-10-05T12:00:00Z")
def test_resumen_calcula_columnas_automaticas():
    _call("v1", 120, "0.20", dia=1, nombre="Ana", negocio="Panadería")  # 0,10/min
    _call("v2", 60, "0.18", dia=2, nombre="Beto")  # 0,18/min
    _call("v3", 0, "0.01", dia=3)  # abandono: sin costo/min
    _call("v4", 90, "0.30", dia=3, track=False)  # sin ApiCost: usa el costo del Call
    _call("prov", 50, "0", dia=4, reportado=False)  # provisional: no cuenta
    res = rl.resumir(rl.filas())
    assert [f.vapi_call_id for f in res.filas] == ["v1", "v2", "v3", "v4"]
    assert [f.n for f in res.filas] == [1, 2, 3, 4]
    assert res.filas[0].quien == "Ana (Panadería)"
    assert [f.costo_min for f in res.filas] == [Decimal("0.1000"), Decimal("0.1800"), None, Decimal("0.2000")]
    assert res.total_seg == 270 and res.total_usd == Decimal("0.6900")
    assert res.costo_min_promedio == Decimal("0.1533")  # 0,69 / 4,5 min
    assert res.costo_min_media_simple == Decimal("0.1600")
    assert res.duracion_promedio_seg == 68
    assert res.debajo_del_limite is False


@freeze_time("2026-10-05T12:00:00Z")
def test_resumen_ultimas_n_y_desde():
    for i in range(1, 5):
        _call(f"v{i}", 60, "0.05", dia=i)
    assert [f.vapi_call_id for f in rl.filas(n=2)] == ["v3", "v4"]
    desde = datetime(2026, 10, 3, tzinfo=rl.TZ)
    assert [f.vapi_call_id for f in rl.filas(desde=desde)] == ["v3", "v4"]
    res = rl.resumir(rl.filas())
    assert res.costo_min_promedio == Decimal("0.0500") and res.debajo_del_limite is True


def test_resumen_vacio():
    res = rl.resumir(rl.filas())
    assert res.debajo_del_limite is None and res.total_usd == 0
    assert rl.texto(res) == "Sin llamadas reportadas."


@freeze_time("2026-10-05T12:00:00Z")
def test_script_corre_como_en_manage_py_shell(capsys, monkeypatch):
    """`manage.py shell < resumen_llamadas.py` hace `exec` con los globals del comando shell."""
    _call("v1", 185, "0.1432", nombre="Ana")
    monkeypatch.setenv("RESUMEN_N", "20")
    src = (HERE / "resumen_llamadas.py").read_text(encoding="utf-8")
    exec(compile(src, "resumen_llamadas.py", "exec"), {"__name__": "django.core.management.commands.shell"})
    out = capsys.readouterr().out
    assert "Costo/min promedio (total/minutos): USD 0.0464" in out
    assert "¿Debajo de USD 0.15/min?: SÍ" in out
    lines = out.strip().splitlines()
    assert lines[-2] == ",".join(rl.COLUMNAS)
    assert lines[-1] == "1,2026-10-01 12:00,Ana,3:05,,,,0.1432,0.0464,vapi_call_id=v1"
