"""¿Es el Instagram del comercio? (leads-ig): casos reales armados a mano, sin red ni base."""

import pytest

from apps.leads import ig_match
from apps.leads.ig_match import CONFIRMADO, DUDOSO, NO_ENCONTRADO
from apps.leads.instagram import PerfilIG
from apps.leads.models import Lead


def lead(nombre="Panadería La Espiga", rubro="gastronomía", localidad="Marcos Juárez, Córdoba", **kw):
    kw.setdefault("types", ["Panadería"])
    return Lead(nombre=nombre, rubro=rubro, localidad=localidad, **kw)  # sin guardar


ESPIGA = lead(telefono="03472 42-1234")


# --- los tres casos que importan -------------------------------------------------------


def test_el_perfil_del_comercio_queda_confirmado():
    perfil = PerfilIG(
        "laespiga.mj",
        nombre="Panadería La Espiga",
        bio="Pan artesanal y facturas 🥐\n📍 Marcos Juárez, Córdoba\n📲 Pedidos al 3472 421234",
        categoria="Bakery",
    )
    ev = ig_match.evaluar(ESPIGA, perfil, "google")
    assert ev.estado == CONFIRMADO
    assert {"localidad", "teléfono", "rubro"} <= set(ev.senales)
    assert ev.similitud == pytest.approx(1.0)


def test_un_homonimo_de_otra_ciudad_no_queda():
    perfil = PerfilIG(
        "panaderialaespiga",
        nombre="La Espiga",
        bio="Panadería artesanal 🌾 Rosario, Santa Fe · Envíos a domicilio",
        categoria="Bakery",
    )
    ev = ig_match.evaluar(ESPIGA, perfil, "google")
    assert ev.estado == NO_ENCONTRADO
    assert "otra zona" in ev.senales


def test_un_nombre_generico_no_alcanza_para_confirmar():
    gimnasio = lead("Gimnasio", rubro="gimnasio", localidad="Leones, Córdoba", types=["Gimnasio"])
    perfil = PerfilIG(
        "gimnasio.leones",
        nombre="Gimnasio Leones",
        bio="Entrená con nosotros 💪 Musculación y funcional. Leones, Córdoba",
        categoria="Gym/Physical Fitness Center",
    )
    ev = ig_match.evaluar(gimnasio, perfil, "google")
    assert ev.estado == DUDOSO
    assert "nombre genérico" in ev.senales


# --- señales -------------------------------------------------------------------------------


def test_el_mismo_nombre_sin_nada_que_lo_respalde_queda_dudoso():
    perfil = PerfilIG("laespiga.oficial", nombre="La Espiga", bio="Pan de masa madre", categoria="Bakery")
    ev = ig_match.evaluar(ESPIGA, perfil, "google")
    assert ev.estado == DUDOSO
    assert ev.puntos < ig_match.UMBRAL_CONFIRMADO


def test_usuario_con_el_pueblo_y_la_localidad_en_la_bio_confirma_sin_nombre_visible():
    perfil = PerfilIG("laespiga.mj", nombre="", bio="Marcos Juárez 🥖")
    assert ig_match.evaluar(ESPIGA, perfil, "google").estado == CONFIRMADO


def test_telefono_por_el_link_de_whatsapp_del_perfil():
    gaucho = lead("Bar El Gaucho", localidad="Saira, Córdoba", telefono="+54 9 3472 55-1234", types=["Bar"])
    perfil = PerfilIG("elgaucho.bar", nombre="El Gaucho", bio="Picadas y cerveza artesanal 🍺", web="https://wa.me/5493472551234")
    ev = ig_match.evaluar(gaucho, perfil, "google")
    assert ev.estado == CONFIRMADO and "teléfono" in ev.senales


def test_la_web_del_perfil_es_la_del_lead():
    muebleria = lead(
        "Mueblería Don Bosco", rubro="mueblería", localidad="Leones, Córdoba", web="www.mueblesdonbosco.com.ar", types=[]
    )
    perfil = PerfilIG(
        "mueblesdb", nombre="Muebles DB", bio="Fábrica de muebles a medida", web="http://mueblesdonbosco.com.ar/catalogo"
    )
    ev = ig_match.evaluar(muebleria, perfil, "google")
    assert ev.estado == CONFIRMADO and "web" in ev.senales


def test_enlazado_desde_la_web_del_comercio_confirma_aunque_el_nombre_cambie():
    estudio = lead("Estudio Pérez & Asociados", rubro="estudio de abogados", web="https://estudioperez.com.ar", types=[])
    perfil = PerfilIG("eplegal", nombre="EP Legal", bio="Asesoramiento jurídico", categoria="Lawyer & Law Firm")
    assert ig_match.evaluar(estudio, perfil, "google").estado != CONFIRMADO
    ev = ig_match.evaluar(estudio, perfil, "web")
    assert ev.estado == CONFIRMADO and "enlace propio" in ev.senales


def test_la_agencia_que_hizo_la_web_no_queda_como_el_instagram_del_comercio():
    perfil = PerfilIG(
        "pixel.agencia",
        nombre="Pixel | Agencia Digital",
        bio="Diseño web y redes para marcas 🚀 Rosario",
        categoria="Advertising/Marketing",
        web="https://pixelagencia.com",
    )
    assert ig_match.evaluar(ESPIGA, perfil, "web").estado == NO_ENCONTRADO


def test_una_calle_con_nombre_de_provincia_no_es_otra_zona():
    perfil = PerfilIG("laespiga.oficial", nombre="La Espiga", bio="Pan de masa madre · Salta 450 · Av. Mendoza y Tucumán 12")
    ev = ig_match.evaluar(ESPIGA, perfil, "google")
    assert "otra zona" not in ev.senales


def test_nombrar_la_propia_provincia_no_es_otra_zona():
    perfil = PerfilIG("laespiga.oficial", nombre="La Espiga", bio="Envíos a Córdoba y Santa Fe")
    assert "otra zona" not in ig_match.evaluar(ESPIGA, perfil, "google").senales


def test_otro_comercio_del_mismo_rubro_en_el_pueblo_no_queda():
    perfil = PerfilIG(
        "donjuan.pan", nombre="Panadería Don Juan", bio="Panadería en Marcos Juárez desde 1980", categoria="Bakery"
    )
    ev = ig_match.evaluar(ESPIGA, perfil, "google")
    assert ev.estado == NO_ENCONTRADO


def test_otro_nombre_en_el_mismo_lugar_que_un_comercio_conocido_queda_dudoso():
    cafe = lead("Café Central", localidad="Leones, Córdoba", types=["Cafetería"])
    perfil = PerfilIG("centralgym", nombre="Central Gym", bio="Musculación y funcional en Leones")
    assert ig_match.evaluar(cafe, perfil, "google").estado == DUDOSO


def test_un_enlace_fuerte_solo_no_alcanza_para_confirmar():
    perfil = PerfilIG("otra.cuenta", nombre="Otra Cuenta", bio="Pedidos al 3472 421234")
    ev = ig_match.evaluar(ESPIGA, perfil, "google")
    assert ev.estado == DUDOSO and "teléfono" in ev.senales


def test_umbrales_con_nombre():
    assert ig_match.UMBRAL_DUDOSO < ig_match.UMBRAL_CONFIRMADO
    # El nombre solo (con rubro) nunca llega a confirmar: hace falta algo que lo respalde.
    assert ig_match.PESO_NOMBRE + ig_match.PUNTOS_RUBRO < ig_match.UMBRAL_CONFIRMADO
    # Un enlace fuerte (teléfono, web, link desde su web) solo tampoco: necesita una señal más.
    assert ig_match.PUNTOS_TELEFONO < ig_match.UMBRAL_CONFIRMADO <= ig_match.PUNTOS_TELEFONO + ig_match.PUNTOS_RUBRO


# --- similitud (también ordena los candidatos de Google antes de pagar el perfil) ----------


@pytest.mark.parametrize(
    "nombre_perfil, usuario, minimo, maximo",
    [
        ("Panadería La Espiga", "laespiga.mj", 0.99, 1.0),
        ("", "panaderialaespiga", 0.99, 1.0),
        ("La Espiga", "", 0.99, 1.0),
        ("", "laespiga.mj", 0.99, 1.0),  # "la" y "mj" sobran: es el mismo nombre
        ("", "laespiga.marcosjuarez", 0.99, 1.0),
        ("", "espigadorada", 0.6, 0.9),  # el nombre está, pero con otra palabra
        ("Panadería Don Juan", "donjuan.pan", 0.0, ig_match.SIMILITUD_PISO),
        ("Ferretería El Tornillo", "eltornillo", 0.0, ig_match.SIMILITUD_PISO),
    ],
)
def test_similitud_nombre(nombre_perfil, usuario, minimo, maximo):
    sim = ig_match.similitud_nombre(ESPIGA, nombre_perfil=nombre_perfil, usuario=usuario)
    assert minimo <= sim <= maximo
