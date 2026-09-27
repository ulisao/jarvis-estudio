"""3.F3: content.example.json del recepcionista IA contra su schema.json.

El armado del asistente de Vapi corre en Node (`npm test` en templates_repo/recepcionista).
Acá se chequea desde Python, que es lo que va a usar ServiceBuilder (3.F4).
"""

import copy
import json
from pathlib import Path

import pytest

RECEPCIONISTA = Path(__file__).resolve().parents[3] / "templates_repo" / "recepcionista"
BOT = RECEPCIONISTA.parent / "bot_whatsapp"
BASE_COMUN = ["version", "nombre", "rubro", "eslogan", "direccion", "localidad", "whatsapp", "horarios", "servicios"]


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _sin_descripciones(valor):
    if isinstance(valor, dict):
        return {k: _sin_descripciones(v) for k, v in valor.items() if k != "description"}
    if isinstance(valor, list):
        return [_sin_descripciones(v) for v in valor]
    return valor


@pytest.fixture
def schema():
    return _load(RECEPCIONISTA / "schema.json")


@pytest.fixture
def ejemplo():
    return _load(RECEPCIONISTA / "content.example.json")


def test_base_comun_igual_que_el_bot(schema):
    bot = _load(BOT / "schema.json")
    props = _sin_descripciones(schema["properties"])
    bot_props = _sin_descripciones(bot["properties"])
    for campo in BASE_COMUN:
        assert campo in schema["required"], campo
        if campo != "servicios":  # el recepcionista no admite [COMPLETAR] en precio
            assert props[campo] == bot_props[campo], campo
    items = props["servicios"]["items"]["properties"]
    bot_items = bot_props["servicios"]["items"]["properties"]
    assert items["titulo"] == bot_items["titulo"]
    assert items["descripcion"] == bot_items["descripcion"]
    assert props["faqs"] == bot_props["faqs"]
    assert schema["definitions"]["texto"] == bot["definitions"]["texto"]
    assert {"faqs", "derivar_a", "agenda"} <= set(schema["required"])


def test_ejemplo_valida_con_jsonschema(schema, ejemplo):
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.Draft7Validator.check_schema(schema)
    jsonschema.validate(ejemplo, schema)


def test_contenido_invalido_falla_con_jsonschema(schema, ejemplo):
    jsonschema = pytest.importorskip("jsonschema")
    for romper in (
        lambda c: c.pop("agenda"),
        lambda c: c.update(agenda={"toma_turnos": True}),
        lambda c: c.update(derivar_a={"nombre": "Carla"}),
        lambda c: c["derivar_a"].update(email="no-es-email"),
        lambda c: c["servicios"][0].update(precio="[COMPLETAR]"),
        lambda c: c.update(saludo="[COMPLETAR]"),
        lambda c: c.update(voz={"proveedor": "otra", "id": "x"}),
        lambda c: c.update(campo_inventado=1),
    ):
        malo = copy.deepcopy(ejemplo)
        romper(malo)
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(malo, schema)

    ok = copy.deepcopy(ejemplo)
    ok["whatsapp"] = "[COMPLETAR]"
    ok["derivar_a"] = {"whatsapp": "[COMPLETAR]"}
    ok["agenda"] = {"toma_turnos": False}
    ok.pop("saludo")
    ok.pop("voz")
    jsonschema.validate(ok, schema)
