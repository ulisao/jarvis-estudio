"""validar_guion: ejemplos de Remotion válidos y los mismos rechazos que `test/guion.test.mjs`."""

import copy
import json
from pathlib import Path

import pytest

from core.contracts.fakes import minimal_guion
from core.contracts.guion import validar_guion

EJEMPLOS = Path(__file__).resolve().parents[2] / "apps" / "marketing" / "remotion" / "ejemplos"


def leer(nombre):
    return json.loads((EJEMPLOS / nombre).read_text(encoding="utf-8"))


def reel():
    return leer("reel-demo-whatsapp.json")


def carrusel():
    return leer("carrusel-senales-web.json")


def rechaza(guion, fragmento):
    errores = validar_guion(guion)
    assert errores, "debería ser inválido"
    assert any(fragmento.lower() in e.lower() for e in errores), errores


def test_ejemplos_validan():
    assert validar_guion(reel()) == []
    assert validar_guion(carrusel()) == []


def test_guion_minimo_del_fake_valida():
    assert validar_guion(minimal_guion()) == []


def test_componente_desconocido():
    g = reel()
    g["escenas"][1]["componente"] = "holograma"
    rechaza(g, "componente")


def test_texto_demasiado_largo():
    g = reel()
    g["escenas"][0]["titulo"] = "x" * 33
    rechaza(g, "máximo 32")


@pytest.mark.parametrize("ruta", ["../secreto.png", "assets/marca/logo-baretta.png"])
def test_asset_fuera_de_trabajos(ruta):
    g = reel()
    g["escenas"][2]["imagen"] = ruta
    rechaza(g, "imagen")


PUBLIC = EJEMPLOS.parent / "public"


def test_asset_inexistente_solo_con_assets_dir():
    assert validar_guion(reel(), assets_dir=PUBLIC) == []  # los assets reales existen
    g = reel()
    g["escenas"][2]["imagen"] = "assets/trabajos/no-existe.webp"
    assert validar_guion(g) == []
    errores = validar_guion(g, assets_dir=PUBLIC)
    assert any("no existe" in e for e in errores)


def test_grabacion_no_exige_archivo():
    g = reel()
    g["escenas"][3] = {"componente": "captura", "video": "grabacion.mp4", "texto": "Demo", "duracion_s": 6, "subtitulo": "Demo"}
    assert validar_guion(g, assets_dir=PUBLIC) == []


def test_reel_largo():
    g = reel()
    for e in g["escenas"]:
        e["duracion_s"] = 12
    rechaza(g, "entre 15 y 60")


def test_reel_corto():
    g = reel()
    g["escenas"] = g["escenas"][:2]
    rechaza(g, "entre 15 y 60")


def test_carrusel_2_escenas():
    g = carrusel()
    g["escenas"] = g["escenas"][:2]
    rechaza(g, "entre 3 y 8")


def test_carrusel_9_escenas():
    g = carrusel()
    while len(g["escenas"]) < 9:
        g["escenas"].append(copy.deepcopy(g["escenas"][1]))
    rechaza(g, "entre 3 y 8")


def test_placa_con_texto_e_items():
    g = carrusel()
    g["escenas"][1]["texto"] = "algo"
    rechaza(g, "exactamente uno")


def test_placa_sin_texto_ni_items():
    g = carrusel()
    del g["escenas"][1]["items"]
    rechaza(g, "exactamente uno")


def test_reel_sin_subtitulo():
    g = reel()
    del g["escenas"][1]["subtitulo"]
    rechaza(g, 'falta "subtitulo"')


def test_reel_sin_duracion():
    g = reel()
    del g["escenas"][1]["duracion_s"]
    rechaza(g, 'falta "duracion_s"')


def test_carrusel_con_duracion():
    g = carrusel()
    g["escenas"][1]["duracion_s"] = 4
    rechaza(g, 'no admite "duracion_s"')


def test_captura_con_imagen_y_video():
    g = reel()
    g["escenas"][3]["video"] = "assets/trabajos/humo-burger.webp"
    rechaza(g, "exactamente uno")


def test_zoom_fuera_de_rango():
    g = reel()
    g["escenas"][3]["zoom"]["escala"] = 3
    rechaza(g, "fuera de rango")


def test_campos_no_previstos():
    g = reel()
    g["extra"] = True
    rechaza(g, "campo no permitido")


def test_entradas_que_no_son_guion():
    assert validar_guion([]) and validar_guion({}) and validar_guion(None)
    g = carrusel()
    g["escenas"][0] = "portada"
    assert validar_guion(g)


# --- formato historia (T1) ---------------------------------------------------


def historia(n=2):
    base = [
        {"componente": "portada", "etiqueta": "Estudio Baretta", "titulo": "Una web simple",
         "sticker": "Encuesta: ¿Tenés web?"},
        {"componente": "placa", "titulo": "Lo esencial", "texto": "Un lugar claro.", "sticker": "Pregunta: ¿qué te frena?"},
        {"componente": "cierre", "cta": "Escribinos."},
        {"componente": "placa", "titulo": "Otra", "items": ["uno", "dos"]},
    ]
    return {"version": 1, "formato": "historia", "es_demo": False, "escenas": base[:n]}


@pytest.mark.parametrize("n", [1, 2, 3, 4])
def test_historia_valida(n):
    assert validar_guion(historia(n)) == []


def test_historia_rechaza_cinco_escenas():
    g = historia(4)
    g["escenas"].append({"componente": "cierre"})
    rechaza(g, "historia: tiene 5 escenas y debe tener entre 1 y 4")


def test_historia_rechaza_sticker_largo():
    g = historia(1)
    g["escenas"][0]["sticker"] = "x" * 121
    rechaza(g, "sticker: texto demasiado largo (máximo 120")
    g["escenas"][0]["sticker"] = "x" * 120
    assert validar_guion(g) == []


def test_historia_rechaza_duracion_y_subtitulo():
    g = historia(1)
    g["escenas"][0]["duracion_s"] = 5
    g["escenas"][0]["subtitulo"] = "hola"
    rechaza(g, 'una historia no admite "duracion_s"')
    rechaza(g, 'una historia no admite "subtitulo"')


def test_sticker_solo_en_historia():
    g = carrusel()
    g["escenas"][0]["sticker"] = "Encuesta: x"
    rechaza(g, 'un carrusel no admite "sticker"')
    r = reel()
    r["escenas"][0]["sticker"] = "Encuesta: x"
    rechaza(r, 'un reel no admite "sticker"')


def test_reel_con_voz_animado_valido():
    import json
    from pathlib import Path

    ruta = Path(__file__).resolve().parents[2] / "apps/marketing/remotion/ejemplos/reel-voz-turnos.json"
    assert validar_guion(json.loads(ruta.read_text(encoding="utf-8"))) == []


def test_reel_sin_voz_necesita_subtitulos():
    import json
    from pathlib import Path

    ruta = Path(__file__).resolve().parents[2] / "apps/marketing/remotion/ejemplos/reel-voz-turnos.json"
    g = json.loads(ruta.read_text(encoding="utf-8"))
    del g["audio"]
    assert validar_guion(g) == []  # con narración alcanza
    for e in g["escenas"]:
        del e["narracion"]
    rechaza(g, 'falta "subtitulo"')


def test_escenas_animadas_solo_en_reel():
    g = carrusel()
    g["escenas"][1] = {"componente": "numero", "valor": 10}
    rechaza(g, "solo para reels")


def test_presentador_es_solo_para_reels():
    import json
    from pathlib import Path

    from django.conf import settings

    from core.contracts.guion import validar_guion

    base = Path(settings.BASE_DIR) / "apps" / "marketing" / "remotion" / "ejemplos"
    g = json.loads((base / "reel-personaje.json").read_text(encoding="utf-8"))
    assert validar_guion(g) == []
    c = json.loads((base / "carrusel-senales-web.json").read_text(encoding="utf-8"))
    c["escenas"][1] = {"componente": "presentador", "texto": "Hola"}
    assert any("solo" in e for e in validar_guion(c))


def test_reel_que_repite_la_narracion_no_valida():
    """2026-12-15: el presentador decía el CTA y el cierre lo repetía (la voz decía lo mismo dos veces)."""
    from core.contracts.guion import _narraciones_repetidas

    escenas = [
        {"narracion": "¿Sabés cuántas consultas te llegan a las once de la noche?"},
        {"narracion": "Si tu negocio pierde consultas fuera de horario, escribime por WhatsApp y te cuento cómo armarlo."},
        {"narracion": "Escribime por WhatsApp y te cuento cómo armarlo para tu negocio."},
    ]
    errores = _narraciones_repetidas(escenas)
    assert len(errores) == 1 and errores[0].startswith("escena 3:") and "escena 2" in errores[0]
    escenas[2]["narracion"] = "Soy Ulises, de Estudio Baretta."
    assert _narraciones_repetidas(escenas) == []
