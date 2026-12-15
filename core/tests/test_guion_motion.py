"""Escenas de motion design (2026-12): mismas reglas que el validador de Node."""

import copy
import json
from pathlib import Path

from core.contracts.guion import validar_guion

EJEMPLO = Path(__file__).resolve().parents[2] / "apps/marketing/remotion/ejemplos/reel-motion-consultas.json"


def _reel():
    return json.loads(EJEMPLO.read_text(encoding="utf-8"))


def _carrusel_con(escena):
    return {
        "version": 1, "formato": "carrusel", "es_demo": False,
        "escenas": [
            {"componente": "portada", "etiqueta": "[ Prueba ]", "titulo": "Hola"},
            escena,
            {"componente": "cierre"},
        ],
    }


def test_el_reel_de_motion_valida():
    assert validar_guion(_reel()) == []


def test_escenas_nuevas_solo_en_reel():
    for comp in ("chat", "pasos", "navegador", "lista"):
        esc = copy.deepcopy(next(e for e in _reel()["escenas"] if e["componente"] == comp))
        for k in ("duracion_s", "narracion", "transicion"):
            esc.pop(k, None)
        errores = validar_guion(_carrusel_con(esc))
        assert any(f'"{comp}" es solo para reels' in e for e in errores), errores


def test_transicion_y_concepto_solo_en_reel():
    g = _carrusel_con({"componente": "placa", "titulo": "x", "texto": "y", "transicion": "zoom"})
    g["concepto"] = "algo"
    errores = validar_guion(g)
    assert any('no admite "transicion"' in e for e in errores)
    assert any('solo un reel lleva "concepto"' in e for e in errores)


def test_navegador_necesita_imagen_o_titulo():
    g = _reel()
    nav = next(e for e in g["escenas"] if e["componente"] == "navegador")
    del nav["titulo"]
    assert any('necesita "imagen" o "titulo"' in e for e in validar_guion(g))


def test_rechaza_transicion_desconocida_y_url_rara():
    g = _reel()
    g["escenas"][0]["transicion"] = "espiral"
    nav = next(e for e in g["escenas"] if e["componente"] == "navegador")
    nav["url"] = "javascript:alert(1)"
    errores = validar_guion(g)
    assert any("valor no permitido" in e for e in errores)
    assert any("formato inválido" in e for e in errores)
