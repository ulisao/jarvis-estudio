"""3.F1: content.example.json de la plantilla landing contra su schema.json.

La validación completa corre en Node (`npm test` en templates_repo/landing). Acá se
chequea desde Python, que es lo que va a usar ServiceBuilder (3.F4).
"""

import copy
import json
from pathlib import Path

import pytest

LANDING = Path(__file__).resolve().parents[3] / "templates_repo" / "landing"
BASE_COMUN = ["version", "nombre", "rubro", "eslogan", "direccion", "localidad", "whatsapp", "horarios", "servicios"]


def _load(name):
    return json.loads((LANDING / name).read_text(encoding="utf-8"))


@pytest.fixture
def schema():
    return _load("schema.json")


@pytest.fixture
def ejemplo():
    return _load("content.example.json")


def test_schema_y_ejemplo_son_json_y_cubren_la_base_comun(schema, ejemplo):
    for campo in BASE_COMUN:
        assert campo in schema["required"], campo
        assert campo in ejemplo, campo
    assert 3 <= len(ejemplo["servicios"]) <= 6
    assert schema["properties"]["servicios"]["minItems"] == 3
    assert schema["properties"]["servicios"]["maxItems"] == 6


def test_ejemplo_valida_con_jsonschema(schema, ejemplo):
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.Draft7Validator.check_schema(schema)
    jsonschema.validate(ejemplo, schema)


def test_contenido_invalido_falla_con_jsonschema(schema, ejemplo):
    jsonschema = pytest.importorskip("jsonschema")
    malo = copy.deepcopy(ejemplo)
    malo["servicios"] = malo["servicios"][:2]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(malo, schema)

    completar = copy.deepcopy(ejemplo)
    completar["whatsapp"] = "[COMPLETAR]"
    completar["colores"]["primario"] = "[COMPLETAR]"
    jsonschema.validate(completar, schema)
