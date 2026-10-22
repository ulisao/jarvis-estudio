"""Normalización del Instagram: mismas reglas y misma tabla que sitio/tests/logica.test.js."""

import json

import pytest
from django.test import Client

from apps.consultas.instagram import instagram_url, normalizar_instagram
from apps.consultas.models import Consulta

# None = inválido (la vista lo guarda como "").
CASOS = [
    ("@foo.bar", "foo.bar"),
    ("foo_bar", "foo_bar"),
    ("https://www.instagram.com/foo.bar/?hl=es", "foo.bar"),
    ("instagram.com/foo", "foo"),
    ("", ""),
    ("no tiene", ""),
    ("foo bar", None),
    ("x" * 31, None),
    ("x" * 30, "x" * 30),
    ("  @Foo  ", "Foo"),
    ("HTTP://INSTAGRAM.COM/foo#x", "foo"),
    ("No tengo", ""),
    ("https://example.com/foo", None),
]


@pytest.mark.parametrize(("entrada", "esperado"), CASOS)
def test_normalizar_instagram_tabla_compartida(entrada, esperado):
    assert normalizar_instagram(entrada) == esperado


def test_normalizar_instagram_none_es_vacio():
    assert normalizar_instagram(None) == ""


def test_instagram_url():
    assert instagram_url("foo.bar") == "https://instagram.com/foo.bar"
    assert instagram_url("") == ""


@pytest.mark.django_db
@pytest.mark.parametrize(("entrada", "guardado"), [("@foo.bar", "foo.bar"), ("foo bar", ""), ("no tiene", ""), ("", "")])
def test_la_vista_normaliza_sin_rechazar(payload, notifier, llm, writer, entrada, guardado):
    payload["instagram"] = entrada
    r = Client().post("/api/ulisao/consultas/", data=json.dumps(payload), content_type="application/json")
    assert r.status_code == 201
    assert Consulta.objects.get().instagram == guardado


@pytest.mark.django_db
def test_la_vista_sin_clave_instagram_deja_vacio(payload, notifier, llm, writer):
    r = Client().post("/api/ulisao/consultas/", data=json.dumps(payload), content_type="application/json")
    assert r.status_code == 201
    assert Consulta.objects.get().instagram == ""
