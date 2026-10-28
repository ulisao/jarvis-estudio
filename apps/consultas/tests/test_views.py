import hashlib
import json

import pytest
from django.conf import settings
from django.test import Client
from django.urls import reverse
from freezegun import freeze_time

from apps.consultas.models import Consulta

URL = "/api/ulisao/consultas/"
pytestmark = pytest.mark.django_db


def post(client, data, **extra):
    body = data if isinstance(data, (str, bytes)) else json.dumps(data)
    return client.post(URL, data=body, content_type="application/json", **extra)


def test_url_reverse():
    assert reverse("consultas:consultas") == URL


def test_post_valido_crea_consulta_201(payload, notifier, llm, writer, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        r = post(Client(), payload, REMOTE_ADDR="1.2.3.4")
    assert r.status_code == 201
    c = Consulta.objects.get()
    assert r.json() == {"ok": True}  # sin el id: no muestra cuántas consultas hay
    assert c.nombre == "Ana" and c.necesidad == "web" and c.canal == "whatsapp"
    assert c.creado_cliente.isoformat().startswith("2026-10-21T12:00:00")
    assert c.estado == "plan_listo"  # el on_commit corrió la tarea (eager)
    assert len(notifier.sent) == 2


def test_ip_se_guarda_solo_hasheada(payload):
    post(Client(), payload, REMOTE_ADDR="1.2.3.4")
    c = Consulta.objects.get()
    esperado = hashlib.sha256((settings.SECRET_KEY + "1.2.3.4").encode()).hexdigest()
    assert c.ip_hash == esperado
    assert "1.2.3.4" not in c.ip_hash


def test_usa_cf_connecting_ip(payload):
    post(Client(), payload, REMOTE_ADDR="10.0.0.1", HTTP_CF_CONNECTING_IP="9.9.9.9")
    c = Consulta.objects.get()
    assert c.ip_hash == hashlib.sha256((settings.SECRET_KEY + "9.9.9.9").encode()).hexdigest()


@pytest.mark.parametrize("campo", ["nombre", "necesidad", "contacto"])
def test_obligatorios(payload, campo):
    payload[campo] = "   "
    r = post(Client(), payload)
    assert r.status_code == 400
    assert campo in r.json()["error"]
    assert Consulta.objects.count() == 0


def test_falta_campo_obligatorio(payload):
    del payload["contacto"]
    assert post(Client(), payload).status_code == 400


def test_necesidad_desconocida_es_otra(payload):
    payload["necesidad"] = "cosa rara"
    assert post(Client(), payload).status_code == 201
    assert Consulta.objects.get().necesidad == "otra"


def test_recorta_largos(payload):
    payload["nombre"] = "x" * 500
    payload["detalle"] = "y" * 5000
    assert post(Client(), payload).status_code == 201
    c = Consulta.objects.get()
    assert len(c.nombre) == 120
    assert len(c.detalle) == 2000


def test_json_invalido():
    assert post(Client(), "{no json").status_code == 400


def test_json_no_objeto():
    assert post(Client(), "[1,2]").status_code == 400


def test_valor_no_string(payload):
    payload["nombre"] = {"a": 1}
    assert post(Client(), payload).status_code == 400


def test_cuerpo_mayor_a_8kb(payload):
    payload["detalle"] = "z" * 9000
    r = post(Client(), payload)
    assert r.status_code == 400
    assert Consulta.objects.count() == 0


def test_creado_invalido_se_ignora(payload):
    payload["creado"] = "ayer"
    assert post(Client(), payload).status_code == 201
    assert Consulta.objects.get().creado_cliente is None


@pytest.mark.parametrize("creado", [
    "2026-13-01T00:00:00",  # mes 13: parse_datetime lanza ValueError
    "2026-10-21T12:00:00+25:00",  # offset fuera de rango
    "0001-01-01T00:00:00+05:00",  # se va de rango al pasarlo a UTC
    "9999-12-31T23:59:59-05:00",
])
def test_creado_fuera_de_rango_se_ignora_sin_500(payload, creado):
    payload["creado"] = creado
    assert post(Client(), payload).status_code == 201
    assert Consulta.objects.get().creado_cliente is None


@pytest.mark.parametrize("campo", ["nombre", "negocio", "detalle", "contacto", "instagram", "creado"])
def test_byte_nulo_en_cualquier_campo_es_400(payload, campo):
    payload[campo] = "a\x00b"
    r = post(Client(), payload)
    assert r.status_code == 400
    assert Consulta.objects.count() == 0


def test_get_no_permitido():
    assert Client().get(URL).status_code == 405


def otra(payload, n):
    """La misma consulta con otro detalle (si no, la deduplicación la descarta)."""
    return {**payload, "detalle": f"consulta {n}"}


def test_rate_limit_por_ip(payload, settings):
    settings.CONSULTAS_MAX_POR_IP_HORA = 2
    c = Client()
    assert post(c, otra(payload, 1), REMOTE_ADDR="5.5.5.5").status_code == 201
    assert post(c, otra(payload, 2), REMOTE_ADDR="5.5.5.5").status_code == 201
    r = post(c, otra(payload, 3), REMOTE_ADDR="5.5.5.5")
    assert r.status_code == 429
    assert Consulta.objects.count() == 2
    # otra IP no afectada
    assert post(c, otra(payload, 4), REMOTE_ADDR="6.6.6.6").status_code == 201


def test_rate_limit_se_libera_a_la_hora(payload, settings):
    settings.CONSULTAS_MAX_POR_IP_HORA = 1
    with freeze_time("2026-10-21 10:00:00") as t:
        assert post(Client(), otra(payload, 1), REMOTE_ADDR="5.5.5.5").status_code == 201
        assert post(Client(), otra(payload, 2), REMOTE_ADDR="5.5.5.5").status_code == 429
        t.tick(3700)
        assert post(Client(), otra(payload, 3), REMOTE_ADDR="5.5.5.5").status_code == 201


def test_rate_limit_ipv6_agrupa_la_red_64(payload, settings):
    # Un cliente IPv6 suele tener una /64 entera: rotar la dirección no saltea el límite.
    settings.CONSULTAS_MAX_POR_IP_HORA = 2
    c = Client()
    assert post(c, otra(payload, 1), REMOTE_ADDR="2001:db8:1:2::1").status_code == 201
    assert post(c, otra(payload, 2), HTTP_CF_CONNECTING_IP="2001:db8:1:2:ffff::9").status_code == 201
    assert post(c, otra(payload, 3), REMOTE_ADDR="2001:db8:1:2:abcd::5").status_code == 429
    assert post(c, otra(payload, 4), REMOTE_ADDR="2001:db8:1:3::1").status_code == 201  # otra /64


def test_tope_diario_global_de_consultas(payload, settings):
    settings.CONSULTAS_MAX_POR_DIA = 2
    with freeze_time("2026-10-21 15:00:00"):
        for i in range(2):
            assert post(Client(), otra(payload, i), REMOTE_ADDR=f"7.7.7.{i}").status_code == 201
        r = post(Client(), otra(payload, 9), REMOTE_ADDR="8.8.8.8")
    assert r.status_code == 429
    assert Consulta.objects.count() == 2


def test_tope_diario_global_usa_el_dia_de_cordoba(payload, settings):
    settings.CONSULTAS_MAX_POR_DIA = 1
    with freeze_time("2026-10-22 02:30:00"):  # 23:30 del 21 en Córdoba
        assert post(Client(), otra(payload, 1), REMOTE_ADDR="7.7.7.1").status_code == 201
        assert post(Client(), otra(payload, 2), REMOTE_ADDR="7.7.7.2").status_code == 429
    with freeze_time("2026-10-22 04:00:00"):  # 01:00 del 22: día nuevo
        assert post(Client(), otra(payload, 3), REMOTE_ADDR="7.7.7.3").status_code == 201


def test_consulta_repetida_en_24_horas_no_se_duplica(payload, notifier, llm, writer, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        assert post(Client(), payload, REMOTE_ADDR="1.1.1.1").status_code == 201
        r = post(Client(), payload, REMOTE_ADDR="2.2.2.2")
    assert r.status_code == 200 and r.json() == {"ok": True}  # para la web es un envío correcto
    assert Consulta.objects.count() == 1
    assert [m for m, _ in llm.calls].count("generate_work_plan") == 1


def test_consulta_repetida_vuelve_a_entrar_despues_de_24_horas(payload):
    with freeze_time("2026-10-21 10:00:00") as t:
        assert post(Client(), payload, REMOTE_ADDR="1.1.1.1").status_code == 201
        t.tick(86400 + 60)
        assert post(Client(), payload, REMOTE_ADDR="1.1.1.1").status_code == 201
    assert Consulta.objects.count() == 2


def test_mismo_contacto_con_otro_detalle_entra(payload):
    assert post(Client(), payload).status_code == 201
    assert post(Client(), otra(payload, 2)).status_code == 201
    assert Consulta.objects.count() == 2


# --- CORS ---------------------------------------------------------------------------


def test_cors_origen_permitido(payload, settings):
    settings.CONSULTAS_ORIGINS = ["https://estudio.example"]
    r = post(Client(), payload, HTTP_ORIGIN="https://estudio.example")
    assert r["Access-Control-Allow-Origin"] == "https://estudio.example"
    assert "Origin" in r["Vary"]


def test_cors_origen_no_permitido(payload, settings):
    settings.CONSULTAS_ORIGINS = ["https://estudio.example"]
    r = post(Client(), payload, HTTP_ORIGIN="https://malo.example")
    assert "Access-Control-Allow-Origin" not in r


def test_cors_sin_config(payload, settings):
    settings.CONSULTAS_ORIGINS = []
    r = post(Client(), payload, HTTP_ORIGIN="https://estudio.example")
    assert "Access-Control-Allow-Origin" not in r


def test_options_preflight_permitido(settings):
    settings.CONSULTAS_ORIGINS = ["https://estudio.example"]
    r = Client().options(URL, HTTP_ORIGIN="https://estudio.example")
    assert r.status_code == 204
    assert r["Access-Control-Allow-Origin"] == "https://estudio.example"
    assert "POST" in r["Access-Control-Allow-Methods"]
    assert "Content-Type" in r["Access-Control-Allow-Headers"]


def test_options_preflight_no_permitido(settings):
    settings.CONSULTAS_ORIGINS = ["https://estudio.example"]
    r = Client().options(URL, HTTP_ORIGIN="https://malo.example")
    assert r.status_code == 204
    assert "Access-Control-Allow-Origin" not in r


def test_error_tambien_lleva_cors(settings):
    settings.CONSULTAS_ORIGINS = ["https://estudio.example"]
    r = post(Client(), "{x", HTTP_ORIGIN="https://estudio.example")
    assert r.status_code == 400
    assert r["Access-Control-Allow-Origin"] == "https://estudio.example"


def test_no_exige_csrf(payload):
    c = Client(enforce_csrf_checks=True)
    assert post(c, payload).status_code == 201
