"""Tests de 1.D3 con un servidor HTTP local falso (stdlib) y MockTransport. Sin red real."""

import ssl
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from core.contracts.ports import LeadNotFound

from apps.leads import webcheck
from apps.leads.models import Lead

NOW = datetime(2026, 9, 26, 5, 0, tzinfo=timezone.utc)

MODERNA = """<!doctype html><html><head>
<meta charset="utf-8"><meta content="width=device-width, initial-scale=1" name="Viewport">
<title>Moderna</title><script>var y = "© 2031";</script></head>
<body><a href="https://wa.me/5493472123456">WhatsApp</a>
<footer><p>&copy; 2026 Moderna SRL</p></footer></body></html>"""

VIEJA = """<html><head><title>Vieja</title></head><body>
<table><tr><td>Bienvenidos desde 1987</td></tr></table>
<p>Tel: 03472 422014</p>
<p>Copyright &copy; 2012-2014 Vieja SA. Todos los derechos reservados.</p>
</body></html>"""

API_WA = """<html><head><meta name="viewport" content="width=device-width"></head>
<body><a href="https://api.whatsapp.com/send?phone=5493472">Escribinos</a></body></html>"""

BIG_SIZE = 300 * 1024
BIG_LIMIT = 64 * 1024


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    seen: list[dict] = []
    counts: dict[str, int] = {}

    def log_message(self, *args):  # silencio en los tests
        pass

    def _send(self, status: int, body: str | bytes = b"", headers: dict | None = None):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):  # noqa: N802
        path = self.path.split("?")[0]
        type(self).seen.append({"path": path, "ua": self.headers.get("User-Agent")})
        type(self).counts[path] = type(self).counts.get(path, 0) + 1
        if path in ("/", "/moderna"):
            self._send(200, MODERNA)
        elif path == "/vieja":
            self._send(200, VIEJA)
        elif path == "/api-wa":
            self._send(200, API_WA)
        elif path == "/redirect":
            self._send(302, "", {"Location": "/moderna"})
        elif path == "/500":
            self._send(500, "<html><meta name=viewport><a href='https://wa.me/1'>x</a></html>")
        elif path == "/flaky":
            if type(self).counts[path] == 1:
                self._send(503, "caído")
            else:
                self._send(200, VIEJA)
        elif path == "/404":
            self._send(404, "<html><meta name=viewport></html>")
        elif path == "/lenta":
            time.sleep(1.0)
            self._send(200, MODERNA)
        elif path == "/goteo":  # headers enseguida y el cuerpo de a un byte (nunca da read timeout)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", "100")
            self.end_headers()
            try:
                for _ in range(100):
                    self.wfile.write(b"x")
                    self.wfile.flush()
                    time.sleep(0.1)
            except (BrokenPipeError, ConnectionResetError):
                pass
        elif path == "/a-privada":
            port = self.server.server_address[1]
            self._send(302, "", {"Location": f"http://10.0.0.1:{port}/moderna"})
        elif path == "/grande":
            head = '<html><body><a href="https://wa.me/549">wa</a>'
            tail = '<meta name="viewport" content="width=device-width"><footer>© 2025</footer></body></html>'
            filler = "<p>" + "x" * (BIG_SIZE - len(head) - len(tail) - 7) + "</p>"
            self._send(200, head + filler + tail)
        else:
            self._send(404, "no")


@pytest.fixture
def server():
    _Handler.seen = []
    _Handler.counts = {}
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    httpd.daemon_threads = True
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    host, port = httpd.server_address[:2]
    yield f"http://{host}:{port}"
    httpd.shutdown()
    httpd.server_close()


def check(url, **kwargs):
    kwargs.setdefault("now", NOW)
    kwargs.setdefault("timeout", 2.0)
    # El servidor falso está en 127.0.0.1 y un puerto al azar: el guard de SSRF lo frenaría.
    kwargs.setdefault("solo_publicas", False)
    return webcheck.check_website(url, **kwargs)


# --- Servidor local -------------------------------------------------------------


def test_web_moderna(server):
    result = check(f"{server}/moderna")
    assert result == {
        "exists": True,
        "url": f"{server}/moderna",
        "final_url": f"{server}/moderna",
        "status": 200,
        "https": False,
        "redirected_to_https": False,
        "viewport": True,
        "response_ms": result["response_ms"],
        "whatsapp_link": True,
        "footer_year": 2026,  # el "2031" del <script> no cuenta (y además es futuro)
        "anuncios": [],
        "social_profile": None,
        "instagram": [],
        "error": None,
        "checked_at": "2026-09-26T05:00:00+00:00",
    }
    assert isinstance(result["response_ms"], int) and result["response_ms"] >= 0


def test_user_agent_identificable(server):
    check(f"{server}/moderna")
    assert _Handler.seen[-1]["ua"] == webcheck.USER_AGENT
    assert "JarvisEstudioBot/1.0" in webcheck.USER_AGENT


def test_web_vieja_sin_viewport_con_copyright_2014(server):
    result = check(f"{server}/vieja")
    assert result["status"] == 200
    assert result["viewport"] is False
    assert result["whatsapp_link"] is False
    assert result["footer_year"] == 2014  # ni 1987 (fuera de rango/lejos) ni el teléfono
    assert result["error"] is None


def test_link_api_whatsapp(server):
    result = check(f"{server}/api-wa")
    assert result["whatsapp_link"] is True
    assert result["viewport"] is True
    assert result["footer_year"] is None


def test_redireccion_sigue_a_la_ruta_final(server):
    result = check(f"{server}/redirect")
    assert result["status"] == 200
    assert result["final_url"] == f"{server}/moderna"
    assert result["url"] == f"{server}/redirect"
    assert result["redirected_to_https"] is False
    assert result["viewport"] is True


def test_500_reintenta_una_vez_y_marca_error(server):
    result = check(f"{server}/500")
    assert result["exists"] is True
    assert result["status"] == 500
    assert result["error"] == "http_5xx"
    assert result["viewport"] is False and result["whatsapp_link"] is False  # no se parsea
    assert _Handler.counts["/500"] == 2


def test_5xx_que_se_recupera_en_el_reintento(server):
    result = check(f"{server}/flaky")
    assert result["status"] == 200
    assert result["error"] is None
    assert _Handler.counts["/flaky"] == 2


def test_404_no_es_error_pero_no_se_parsea(server):
    result = check(f"{server}/404")
    assert result["status"] == 404
    assert result["error"] is None
    assert result["viewport"] is False


def test_lenta_da_timeout_con_un_reintento(server):
    start = time.perf_counter()
    result = check(f"{server}/lenta", timeout=0.3)
    elapsed = time.perf_counter() - start
    assert result["exists"] is True
    assert result["error"] == "timeout"
    assert result["status"] is None and result["final_url"] is None and result["response_ms"] is None
    assert _Handler.counts["/lenta"] == 2
    assert elapsed < 3


def test_pagina_grande_se_corta_en_el_limite(server):
    result = check(f"{server}/grande", max_bytes=BIG_LIMIT)
    assert result["status"] == 200
    assert result["whatsapp_link"] is True  # está al principio
    assert result["viewport"] is False  # está después del límite: no se leyó
    assert result["footer_year"] is None
    completa = check(f"{server}/grande", max_bytes=BIG_SIZE * 2)
    assert completa["viewport"] is True and completa["footer_year"] == 2025


def test_sin_esquema_prueba_https_y_cae_a_http(server):
    # El servidor habla HTTP plano: el intento https falla (TLS) y se usa http://.
    sin_esquema = server.removeprefix("http://") + "/moderna"
    result = check(sin_esquema)
    assert result["url"] == sin_esquema
    assert result["final_url"] == f"{server}/moderna"
    assert result["https"] is False
    assert result["error"] is None
    assert result["viewport"] is True


def test_conexion_rechazada():
    # Puerto que se abre y se cierra: nadie escucha.
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = httpd.server_address[1]
    httpd.server_close()
    result = check(f"http://127.0.0.1:{port}/")
    assert result["exists"] is True
    assert result["error"] == "connection"


# --- Sin web / esquema / clasificación (MockTransport, sin red) -----------------


@pytest.mark.parametrize("web", ["", "   ", None])
def test_sin_web(web):
    assert webcheck.check_website(web, now=NOW) == {"exists": False, "checked_at": "2026-09-26T05:00:00+00:00"}


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


def test_http_que_redirige_a_https():
    def handler(request):
        if request.url.scheme == "http":
            return httpx.Response(301, headers={"Location": "https://negocio.com.ar/"})
        return httpx.Response(200, html=MODERNA)

    result = check("http://negocio.com.ar", client=_client(handler))
    assert result["https"] is True
    assert result["redirected_to_https"] is True
    assert result["final_url"] == "https://negocio.com.ar/"


def test_sin_esquema_con_https_andando_no_prueba_http():
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(200, html=MODERNA)

    result = check("negocio.com.ar", client=_client(handler))
    assert seen == ["https://negocio.com.ar"]
    assert result["https"] is True and result["redirected_to_https"] is False


def _raiser(exc_factory):
    calls = []

    def handler(request):
        calls.append(str(request.url))
        raise exc_factory(request)

    return handler, calls


def test_error_ssl_no_reintenta_y_cae_a_http_sin_esquema():
    def handler(request):
        if request.url.scheme == "https":
            try:
                raise ssl.SSLCertVerificationError("certificate verify failed")
            except ssl.SSLError as exc:
                raise httpx.ConnectError("handshake", request=request) from exc
        return httpx.Response(200, html=VIEJA)

    result = check("negocio.com.ar", client=_client(handler))
    assert result["error"] is None and result["https"] is False and result["status"] == 200

    only_https = check("https://negocio.com.ar", client=_client(handler))
    assert only_https["error"] == "ssl"


def test_error_dns_no_prueba_http():
    handler, calls = _raiser(
        lambda r: httpx.ConnectError("[Errno -2] Name or service not known", request=r)
    )
    result = check("noexiste.com.ar", client=_client(handler))
    assert result["error"] == "dns"
    assert calls == ["https://noexiste.com.ar"]


def test_timeout_reintenta_una_vez_por_esquema():
    handler, calls = _raiser(lambda r: httpx.ReadTimeout("lento", request=r))
    result = check("lento.com.ar", client=_client(handler))
    assert result["error"] == "timeout"
    assert calls == ["https://lento.com.ar"] * 2 + ["http://lento.com.ar"] * 2


def test_perfil_de_facebook():
    result = check("https://www.facebook.com/negocio", client=_client(lambda r: httpx.Response(200, html=API_WA)))
    assert result["social_profile"] == "facebook"
    plain = check("https://negocio.com.ar", client=_client(lambda r: httpx.Response(200, html=API_WA)))
    assert plain["social_profile"] is None


def test_url_invalida():
    result = check("ftp://negocio.com.ar")
    assert result["exists"] is True and result["error"] == "invalid_url"


# --- Instagram enlazado (leads-ig) -----------------------------------------------

CON_IG = """<html><head><meta name="viewport" content="width=device-width"></head><body>
<header><a href="https://www.instagram.com/laespiga.mj/">IG</a></header>
<script>var x = '<a href="https://instagram.com/del.script">';</script>
<a href="https://instagram.com/p/C1abc/">un post</a>
<a href="https://www.instagram.com/LaEspiga.MJ?igsh=x">otra vez el mismo</a>
<footer>Hecho por <a href="https://instagram.com/pixel.agencia">@pixel.agencia</a>
<a href="https://instagram.com/tercero">x</a><a href="https://instagram.com/cuarto">y</a></footer>
</body></html>"""


def test_parse_html_junta_los_instagram_enlazados_en_orden_y_sin_repetir():
    assert webcheck.parse_html(CON_IG, max_year=2026)["instagram"] == ["laespiga.mj", "pixel.agencia", "tercero"]
    assert webcheck.parse_html(MODERNA, max_year=2026)["instagram"] == []


def test_check_website_guarda_el_instagram_que_enlaza_la_pagina():
    result = check("https://negocio.com.ar", client=_client(lambda r: httpx.Response(200, html=CON_IG)))
    assert result["instagram"] == ["laespiga.mj", "pixel.agencia", "tercero"]
    assert result["social_profile"] is None


def test_la_web_es_un_perfil_de_instagram():
    result = check("https://www.instagram.com/LaEspiga.MJ/", client=_client(lambda r: httpx.Response(200, html=CON_IG)))
    assert result["social_profile"] == "instagram"
    assert result["instagram"] == ["laespiga.mj"]  # la página de Instagram no se lee


def test_perfil_de_instagram_que_no_responde_igual_da_el_usuario():
    handler, _ = _raiser(lambda r: httpx.ConnectError("[Errno -2] Name or service not known", request=r))
    result = check("instagram.com/laespiga.mj", client=_client(handler))
    assert result["error"] == "dns" and result["instagram"] == ["laespiga.mj"]


def test_web_que_redirige_a_su_instagram():
    def handler(request):
        if request.url.host == "negocio.com.ar":
            return httpx.Response(302, headers={"Location": "https://www.instagram.com/laespiga.mj/"})
        return httpx.Response(200, html=CON_IG)

    result = check("https://negocio.com.ar", client=_client(handler))
    assert result["social_profile"] == "instagram" and result["instagram"] == ["laespiga.mj"]


def test_con_4xx_no_lee_los_enlaces():
    result = check("https://negocio.com.ar", client=_client(lambda r: httpx.Response(404, html=CON_IG)))
    assert result["instagram"] == []


def test_now_naive_rechazado():
    with pytest.raises(ValueError):
        webcheck.check_website("", now=datetime(2026, 1, 1))


# --- Persistencia ---------------------------------------------------------------


@pytest.mark.django_db
def test_check_lead_guarda_en_web_check(server):
    lead = Lead.objects.create(nombre="Moderna", web=f"{server}/moderna")
    result = webcheck.check_lead(lead.pk, now=NOW, timeout=2.0, solo_publicas=False)
    lead.refresh_from_db()
    assert lead.web_check == result
    assert lead.web_check["viewport"] is True
    assert lead.to_contract().web_check["checked_at"] == "2026-09-26T05:00:00+00:00"


@pytest.mark.django_db
def test_check_lead_inexistente():
    with pytest.raises(LeadNotFound):
        webcheck.check_lead(999_999)


@pytest.mark.django_db
def test_check_leads_varios_con_y_sin_web(server):
    from apps.leads.repository import DjangoLeadRepository

    sin_web = Lead.objects.create(nombre="Sin web")
    vieja = Lead.objects.create(nombre="Vieja", web=f"{server}/vieja")
    caida = Lead.objects.create(nombre="Caída", web=f"{server}/500")
    contrato = DjangoLeadRepository().get(vieja.pk)  # también acepta ct.Lead

    out = webcheck.check_leads([sin_web, contrato, caida.pk, 123_456], now=NOW, timeout=2.0, solo_publicas=False)

    assert set(out) == {sin_web.pk, vieja.pk, caida.pk}
    sin_web.refresh_from_db(), vieja.refresh_from_db(), caida.refresh_from_db()
    assert sin_web.web_check == {"exists": False, "checked_at": "2026-09-26T05:00:00+00:00"}
    assert vieja.web_check["footer_year"] == 2014 and vieja.web_check["viewport"] is False
    assert caida.web_check["exists"] is True and caida.web_check["error"] == "http_5xx"


# --- SSRF y tiempo total (blindaje 2026-10-28) --------------------------------------


@pytest.mark.parametrize(
    "ip, publica",
    [
        ("127.0.0.1", False), ("10.1.2.3", False), ("172.16.0.1", False), ("192.168.1.1", False),
        ("169.254.169.254", False), ("100.64.0.1", False), ("0.0.0.0", False), ("224.0.0.1", False),
        ("240.0.0.1", False), ("::1", False), ("fe80::1", False), ("fc00::1", False),
        ("::ffff:127.0.0.1", False), ("2002:7f00:1::", False), ("64:ff9b::a00:1", False), ("ff02::1", False),
        ("8.8.8.8", True), ("200.45.12.3", True), ("2001:4860:4860::8888", True),
    ],
)
def test_ip_publica(ip, publica):
    assert webcheck.ip_publica(ip) is publica


def test_por_defecto_no_se_conecta_a_la_red_local(server):
    result = webcheck.check_website(f"{server}/moderna", now=NOW, timeout=2.0)
    assert result["exists"] is True and result["error"] == "invalid_url"
    assert result["status"] is None and result["final_url"] is None
    assert _Handler.seen == []  # ni siquiera llegó el request


def test_hostname_que_resuelve_a_una_ip_privada_se_frena_antes_de_conectar(monkeypatch):
    real = webcheck.socket.getaddrinfo

    def fake(host, port, *args, **kwargs):
        if host == "interna.example":
            return [(2, 1, 6, "", ("10.0.0.5", port))]
        if host == "mixta.example":  # un registro público y uno privado: no pasa
            return [(2, 1, 6, "", ("8.8.8.8", port)), (2, 1, 6, "", ("192.168.0.2", port))]
        return real(host, port, *args, **kwargs)

    monkeypatch.setattr(webcheck.socket, "getaddrinfo", fake)
    for host in ("interna.example", "mixta.example"):
        result = webcheck.check_website(f"http://{host}/", now=NOW, timeout=1.0)
        assert result["error"] == "invalid_url", host


def test_puerto_que_no_es_80_ni_443_se_frena(monkeypatch):
    monkeypatch.setattr(webcheck, "ip_publica", lambda ip: True)  # aunque la IP pasara
    result = webcheck.check_website("http://127.0.0.1:8080/", now=NOW, timeout=1.0)
    assert result["error"] == "invalid_url"


def test_cada_redireccion_se_vuelve_a_validar(server, monkeypatch):
    port = int(server.rsplit(":", 1)[1])
    # El primer salto (al servidor falso) pasa; la redirección a 10.0.0.1 no llega a conectarse.
    monkeypatch.setattr(webcheck, "ALLOWED_PORTS", (port,))
    monkeypatch.setattr(webcheck, "ip_publica", lambda ip: ip == "127.0.0.1")
    result = webcheck.check_website(f"{server}/a-privada", now=NOW, timeout=1.0)
    assert result["error"] == "invalid_url"
    assert [s["path"] for s in _Handler.seen] == ["/a-privada"]
    assert webcheck.check_website(f"{server}/moderna", now=NOW, timeout=1.0)["status"] == 200


def test_pagina_que_gotea_corta_por_el_tiempo_total(server):
    start = time.perf_counter()
    result = check(f"{server}/goteo", deadline_s=0.5)
    elapsed = time.perf_counter() - start
    assert result["error"] == "timeout"
    assert elapsed < 3
    assert _Handler.counts["/goteo"] == 1  # pasado el tiempo total no se reintenta


def test_final_url_larga_se_recorta():
    largo = "https://negocio.com.ar/" + "a" * 3000
    result = check(largo, client=_client(lambda r: httpx.Response(200, html=MODERNA)))
    assert len(result["final_url"]) == webcheck.FINAL_URL_MAX


# --- Píxeles de publicidad (anuncios) ----------------------------------------------

CON_PIXELES = """<html><head>
<script>!function(f,b,e,v,n,t,s){}(window,document,'script','https://connect.facebook.net/en_US/fbevents.js');
fbq('init', '123456789012345');</script>
<script async src="https://www.googletagmanager.com/gtag/js?id=AW-987654321"></script>
<script>gtag('config', 'AW-987654321');</script>
<script>ttq.load('C1234567890');</script>
</head><body>Hola</body></html>"""

SOLO_ANALYTICS = """<html><head>
<script async src="https://www.googletagmanager.com/gtag/js?id=G-ABC123XYZ"></script>
<script>gtag('config', 'G-ABC123XYZ');</script></head><body>Hola</body></html>"""


def test_anuncios_detecta_meta_google_ads_y_tiktok_en_orden():
    assert webcheck.anuncios(CON_PIXELES) == ["meta", "google_ads", "tiktok"]
    assert webcheck.parse_html(CON_PIXELES, max_year=2026)["anuncios"] == ["meta", "google_ads", "tiktok"]


def test_anuncios_ignora_google_analytics_solo_y_paginas_sin_pixel():
    assert webcheck.anuncios(SOLO_ANALYTICS) == []
    assert webcheck.parse_html(MODERNA, max_year=2026)["anuncios"] == []
    assert webcheck.anuncios("") == []


def test_anuncios_detecta_pixel_de_meta_por_imagen_noscript():
    html = '<noscript><img src="https://www.facebook.com/tr?id=123&ev=PageView&noscript=1"/></noscript>'
    assert webcheck.anuncios(html) == ["meta"]
