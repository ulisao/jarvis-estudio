"""3.F2: content.example.json del bot de WhatsApp contra su schema.json.

La validación completa y el armado del flujo n8n corren en Node (`npm test` en
templates_repo/bot_whatsapp). Acá se chequea desde Python, que es lo que va a usar
ServiceBuilder (3.F4).
"""

import copy
import json
from pathlib import Path

import pytest

BOT = Path(__file__).resolve().parents[3] / "templates_repo" / "bot_whatsapp"
LANDING = BOT.parent / "landing"
BASE_COMUN = ["version", "nombre", "rubro", "eslogan", "direccion", "localidad", "whatsapp", "horarios", "servicios"]


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def schema():
    return _load(BOT / "schema.json")


@pytest.fixture
def ejemplo():
    return _load(BOT / "content.example.json")


def _sin_descripciones(valor):
    if isinstance(valor, dict):
        return {k: _sin_descripciones(v) for k, v in valor.items() if k != "description"}
    if isinstance(valor, list):
        return [_sin_descripciones(v) for v in valor]
    return valor


def test_base_comun_igual_que_la_landing(schema):
    landing = _load(LANDING / "schema.json")
    bot_props = _sin_descripciones(schema["properties"])
    landing_props = _sin_descripciones(landing["properties"])
    for campo in BASE_COMUN:
        assert campo in schema["required"], campo
        if campo != "servicios":  # la landing pide 3-6 servicios; el bot, 1-20
            assert bot_props[campo] == landing_props[campo], campo
    assert bot_props["servicios"]["items"] == landing_props["servicios"]["items"]
    assert schema["definitions"]["texto"] == landing["definitions"]["texto"]
    assert {"faqs", "derivar_a"} <= set(schema["required"])


def test_ejemplo_valida_con_jsonschema(schema, ejemplo):
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.Draft7Validator.check_schema(schema)
    jsonschema.validate(ejemplo, schema)


def test_contenido_invalido_falla_con_jsonschema(schema, ejemplo):
    jsonschema = pytest.importorskip("jsonschema")
    for romper in (
        lambda c: c.pop("faqs"),
        lambda c: c["derivar_a"].update(email="no-es-email"),
        lambda c: c["faqs"][0].update(respuesta=" "),
        lambda c: c.update(campo_inventado=1),
    ):
        malo = copy.deepcopy(ejemplo)
        romper(malo)
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(malo, schema)

    completar = copy.deepcopy(ejemplo)
    completar["whatsapp"] = "[COMPLETAR]"
    completar["derivar_a"]["email"] = "[COMPLETAR]"
    completar["faqs"][0]["respuesta"] = "[COMPLETAR]"
    jsonschema.validate(completar, schema)
