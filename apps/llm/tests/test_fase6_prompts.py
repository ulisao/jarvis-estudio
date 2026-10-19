"""6.I1: tema (`diseno.tema`) y fotos útiles (`BrandProfile.fotos_utiles`)."""

from __future__ import annotations

import json

from apps.llm import brand, content

from .test_brand import GIF, GOOD, JPEG, PNG, reply
from .test_content import base_content, schema_of

TEMAS = ("oscuro", "editorial", "calido", "color", "profesional", "tipografico")


# --- brand_profile v2: fotos_utiles --------------------------------------------


def test_prompt_brand_v2_pide_fotos_utiles():
    p = brand.load_brand_prompt()
    assert p.version == 2
    assert "fotos_utiles" in p.text and "flyers" in p.text.lower() and "6" in p.text


def test_parse_fotos_utiles_valida_rango_dedup_y_tope():
    data = {**GOOD, "fotos_utiles": [3, 1, 1, "2", 9, -1, True, None, 2.0, 0, 4, 5, 6]}
    perfil = brand.parse_profile(json.dumps(data), n_images=7)
    assert perfil.fotos_utiles == [3, 1, 2, 0, 4, 5]


def test_parse_fotos_utiles_sin_n_images_no_valida_rango():
    perfil = brand.parse_profile(json.dumps({**GOOD, "fotos_utiles": [0, 12]}))
    assert perfil.fotos_utiles == [0, 12]


def test_parse_respuesta_vieja_sin_fotos_utiles_da_lista_vacia():
    assert brand.parse_profile(json.dumps(GOOD), n_images=3).fotos_utiles == []
    assert brand.parse_profile(json.dumps({**GOOD, "fotos_utiles": "0,1"}), n_images=3).fotos_utiles == []


def test_analyze_brand_descarta_indices_fuera_de_rango(llm, sdk):
    sdk.queue.append(reply({**GOOD, "fotos_utiles": [1, 0, 5]}))
    perfil = llm.analyze_brand({"nombre": "X"}, [JPEG, PNG])
    assert perfil.fotos_utiles == [1, 0]


def test_analyze_brand_mapea_indices_a_la_lista_original(llm, sdk):
    # la imagen 0 es inválida y no se manda: el modelo ve [JPEG, PNG] = originales [1, 2]
    sdk.queue.append(reply({**GOOD, "fotos_utiles": [1, 0]}))
    perfil = llm.analyze_brand({"nombre": "X"}, [b"basura", JPEG, PNG])
    assert perfil.fotos_utiles == [2, 1]


def test_analyze_brand_sin_fotos_utiles_en_la_respuesta(llm, sdk):
    sdk.queue.append(reply())
    assert llm.analyze_brand({"nombre": "X"}, [JPEG, GIF]).fotos_utiles == []


# --- content_landing v3: tema --------------------------------------------------


def test_prompt_landing_v4_tema_rubros_y_senales():
    p = content.load_content_prompt("landing")
    assert p.version == 4
    for tema in TEMAS:
        assert f"`{tema}`" in p.text
    for par in (
        "gastronomia→`calido`",
        "ropa→`editorial`",
        "cosmetica→`editorial`",
        "gimnasio→`oscuro`",
        "abogados→`profesional`",
        "inmobiliaria→`profesional`",
        "arquitectura→`tipografico`",
        "tiendas→`color`",
    ):
        assert par in p.text, par
    for senal in ("estilo_fotos", "tono", "paleta", "palabras_clave", "destacados"):
        assert senal in p.text
    # rubro: texto libre específico, no la clave normalizada
    assert "cafetería" in p.text and "estudio jurídico" in p.text


def test_system_describe_tema_aunque_el_schema_no_lo_tenga():
    p = content.load_content_prompt("landing")
    schema = {"type": "object", "properties": {"diseno": {"type": "object", "properties": {}}}}
    system = content.system_text(p, schema)
    for tema in TEMAS:
        assert tema in system


# --- postprocess: tema ------------------------------------------------------


def con_tema(tema, **resto):
    data = base_content()
    data["diseno"] = {"tema": tema, **resto}
    return content.postprocess(data, {}, schema_of("landing"))


def test_postprocess_conserva_tema_valido():
    for tema in TEMAS:
        assert con_tema(tema)["diseno"]["tema"] == tema


def test_postprocess_conserva_tema_junto_a_otras_claves_validas():
    out = con_tema("oscuro", hero="foto", tipografia="comic")
    assert out["diseno"] == {"tema": "oscuro", "hero": "foto"}


def test_postprocess_descarta_tema_fuera_del_enum():
    for malo in ("neon", "Oscuro", 3, None, ["oscuro"], "[COMPLETAR]"):
        out = con_tema(malo)
        assert "diseno" not in out or "tema" not in out["diseno"]


def test_postprocess_diseno_solo_con_tema_invalido_se_saca():
    assert "diseno" not in con_tema("neon")


def test_postprocess_tema_con_schema_que_ya_lo_tiene():
    schema = schema_of("landing")
    schema["properties"]["diseno"]["properties"]["tema"] = {"enum": list(TEMAS)}
    data = base_content()
    data["diseno"] = {"tema": "calido"}
    assert content.postprocess(data, {}, schema)["diseno"] == {"tema": "calido"}
