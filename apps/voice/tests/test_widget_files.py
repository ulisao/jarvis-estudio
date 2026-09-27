"""`GET /voice/widget/<archivo>`: Jarvis sirve el widget de `web_widget/` (2.V4)."""

import pytest

pytestmark = pytest.mark.urls("apps.voice.tests.urls")


@pytest.mark.parametrize(
    "name,ctype",
    [
        ("jarvis-voice.js", "text/javascript"),
        ("jarvis-voice.css", "text/css"),
        ("demo.html", "text/html"),
    ],
)
def test_sirve_los_archivos_del_widget(client, name, ctype):
    resp = client.get(f"/voice/widget/{name}")
    assert resp.status_code == 200
    assert resp["Content-Type"].startswith(ctype)
    assert resp["X-Content-Type-Options"] == "nosniff"
    assert "max-age=300" in resp["Cache-Control"]
    assert len(resp.content) > 100


def test_js_se_puede_cargar_desde_otro_origen(client):
    resp = client.get("/voice/widget/jarvis-voice.js")
    assert resp["Access-Control-Allow-Origin"] == "*"
    assert b"data-status-url" in resp.content


@pytest.mark.parametrize("name", ["package.json", "README.md", "..%2Fmanage.py", "test", ".gitkeep"])
def test_solo_lista_cerrada(client, name):
    assert client.get(f"/voice/widget/{name}").status_code == 404


def test_post_no_permitido(client):
    assert client.post("/voice/widget/jarvis-voice.js").status_code == 405


def test_archivo_faltante_da_404(client, monkeypatch, tmp_path):
    from apps.voice import views

    monkeypatch.setattr(views, "widget_dir", lambda: tmp_path)
    assert client.get("/voice/widget/jarvis-voice.js").status_code == 404
