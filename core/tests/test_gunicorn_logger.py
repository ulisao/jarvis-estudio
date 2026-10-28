"""El access log de gunicorn no guarda secretos ni teléfonos de las rutas `/tg/...`."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from gunicorn.config import Config

from core.gunicorn_logger import MaskedLogger, enmascarar


@pytest.mark.parametrize(
    "path, esperado",
    [
        ("/tg/llamar/+5493472555555", "/tg/llamar/…"),
        ("/tg/llamar/%2B5493472555555?x=1", "/tg/llamar/…"),
        ("/tg/un_secreto_viejo_0123456789", "/tg/…"),
        ("/tg/webhook/", "/tg/webhook/"),
        ("/healthz", "/healthz"),
        ("/api/ulisao/consultas/", "/api/ulisao/consultas/"),
        ("", ""),
    ],
)
def test_enmascarar(path, esperado):
    assert enmascarar(path) == esperado


def _atoms(path, query=""):
    environ = {
        "REQUEST_METHOD": "GET",
        "RAW_URI": path + (f"?{query}" if query else ""),
        "PATH_INFO": path,
        "QUERY_STRING": query,
        "SERVER_PROTOCOL": "HTTP/1.1",
        "REMOTE_ADDR": "172.18.0.5",
    }
    resp = SimpleNamespace(status="200 OK", sent=10, headers=[])
    req = SimpleNamespace(headers=[])
    return MaskedLogger(Config()).atoms(resp, req, environ, timedelta(seconds=1))


def test_la_linea_del_access_log_no_lleva_el_telefono():
    atoms = _atoms("/tg/llamar/+5493472555555", "a=1")
    assert atoms["r"] == "GET /tg/llamar/… HTTP/1.1"
    assert atoms["U"] == "/tg/llamar/…" and atoms["q"] == ""
    assert "5493472555555" not in " ".join(str(v) for v in atoms.values())


def test_las_demas_rutas_quedan_igual():
    atoms = _atoms("/api/ulisao/consultas/", "x=1")
    assert atoms["r"] == "GET /api/ulisao/consultas/?x=1 HTTP/1.1"
    assert atoms["U"] == "/api/ulisao/consultas/"
