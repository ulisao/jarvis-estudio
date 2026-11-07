from pathlib import Path

from apps.marketing import contexto
from core.contracts.guion import validar_guion

PUBLIC = Path(__file__).resolve().parents[1] / "remotion" / "public"
SITIO = Path(__file__).resolve().parents[3] / "sitio" / "index.html"


def test_assets_permitidos_existen_en_public_del_render():
    ctx = contexto.contexto_estudio()
    assert ctx["assets"]
    for a in ctx["assets"]:
        assert a.startswith("assets/trabajos/") and (PUBLIC / a).is_file(), a


def test_assets_aceptados_por_el_validador_del_guion():
    ctx = contexto.contexto_estudio()
    guion = {
        "version": 1, "formato": "carrusel", "es_demo": False,
        "escenas": [
            {"componente": "portada", "etiqueta": "Trabajos", "titulo": "Un trabajo"},
            {"componente": "captura", "imagen": ctx["assets"][0], "texto": "Así se ve."},
            {"componente": "cierre", "cta": "Escribinos."},
        ],
    }
    assert validar_guion(guion, assets_dir=PUBLIC) == []


def test_trabajos_y_servicios_son_los_de_la_web():
    ctx = contexto.contexto_estudio()
    html = SITIO.read_text(encoding="utf-8")
    assert {t["nombre"] for t in ctx["trabajos"]} >= {"Friese", "CanchaClick", "Humo Burger", "Ulisao"}
    for t in ctx["trabajos"]:
        assert t["nombre"] in html
        if t.get("asset"):
            assert t["asset"] in ctx["assets"]
    assert {p["nombre"] for p in ctx["planes"]} == {"Presencia", "Atención", "A medida"}
    assert len(ctx["servicios"]) == 4


def test_humo_burger_anonimo():
    ctx = contexto.contexto_estudio()
    humo = next(t for t in ctx["trabajos"] if t["nombre"] == "Humo Burger")
    assert "anónim" in humo["reglas"].lower()
    assert "marcos juárez" not in str(humo).lower()
