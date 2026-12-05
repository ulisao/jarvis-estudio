"""Chequeos de configuración de `core.checks` (blindaje y confiabilidad, 2026-10-28)."""

from core import checks


def ids(messages):
    return [m.id for m in messages]


# --- R1: el panel no puede salir por el host público ------------------------------------------


def test_panel_en_el_host_publico_es_error_de_deploy_y_aviso(settings):
    settings.PERSONAL_BACKEND = "db"
    settings.PUBLIC_BASE_URL = "https://jarvis.ejemplo.com"
    settings.PANEL_BASE_URL = "https://jarvis.ejemplo.com"
    assert ids(checks.check_panel_base_url_deploy(None)) == ["jarvis.E001"]
    assert ids(checks.check_panel_base_url(None)) == ["jarvis.W002"]


def test_panel_en_su_host_no_avisa(settings):
    settings.PERSONAL_BACKEND = "db"
    settings.PUBLIC_BASE_URL = "https://jarvis.ejemplo.com"
    settings.PANEL_BASE_URL = "https://jarvis-admin.ejemplo.com/"
    assert checks.check_panel_base_url_deploy(None) == []
    assert checks.check_panel_base_url(None) == []


def test_sin_origenes_de_consultas_avisa_en_deploy(settings):
    # Sin CORS la web del estudio no puede mandar consultas: el chat cae siempre a WhatsApp.
    settings.CONSULTAS_ORIGINS = []
    assert ids(checks.check_consultas_origins(None)) == ["jarvis.W003"]
    settings.CONSULTAS_ORIGINS = ["https://estudiobaretta.com.ar"]
    assert checks.check_consultas_origins(None) == []


def test_con_notion_el_panel_no_importa(settings):
    settings.PERSONAL_BACKEND = "notion"
    settings.PUBLIC_BASE_URL = settings.PANEL_BASE_URL = "https://jarvis.ejemplo.com"
    assert checks.check_panel_base_url_deploy(None) == []
