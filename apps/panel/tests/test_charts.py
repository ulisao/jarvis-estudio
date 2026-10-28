from apps.panel import charts


def test_vacio_no_rompe():
    s = charts.sparkline([])
    assert s["path"] == "" and s["area"] == ""


def test_un_solo_punto_es_linea_plana():
    s = charts.sparkline([5])
    assert s["path"].startswith("M")
    assert s["last"] is not None


def test_path_suave_con_curvas():
    s = charts.sparkline([1, 3, 2, 5, 4], width=100, height=40)
    assert s["path"].startswith("M")
    assert "C" in s["path"]
    assert s["area"].endswith("Z")


def test_ultimo_punto_dentro_del_lienzo():
    s = charts.sparkline([0, 10, 5], width=120, height=50, pad=4)
    x, y = s["last"]
    assert x == 116
    assert 4 <= y <= 46


def test_valores_iguales_no_dividen_por_cero():
    s = charts.sparkline([3, 3, 3], width=100, height=40)
    assert "nan" not in s["path"].lower()


def test_el_maximo_queda_arriba():
    s = charts.sparkline([0, 10], width=100, height=40, pad=4)
    assert s["points"][1][1] < s["points"][0][1]


def test_baseline_dentro_del_lienzo():
    s = charts.sparkline([0, 10], width=100, height=40, pad=4)
    assert 4 <= s["baseline"] <= 36


def test_percent_acotado():
    assert charts.percent(5, 10) == 50
    assert charts.percent(20, 10) == 100
    assert charts.percent(1, 0) == 0
