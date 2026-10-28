"""Integración de Fase 11 (11.Q): lo personal y los planes viven en la base y se ven en el panel.

Se simula `PERSONAL_BACKEND=db` apuntando `JARVIS_PORTS` a los adaptadores de `apps.estudio` (el valor
real del `.env` no importa: los tests lo pisan). Piezas reales: webhook de Telegram, lenguaje natural,
vista de consultas, `DbWorkPlanWriter`, brief diario, `importar_notion` (Notion con respx) y el panel.
Cero red: Telegram y Notion mockeados, LLM fake.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone as dt_timezone
from typing import Any

import httpx
import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client
from freezegun import freeze_time

from apps.consultas.models import Consulta
from apps.estudio.adapters import DbPersonalContext, DbWorkPlanWriter
from apps.estudio.models import Idea, PlanTrabajo, Tarea
from core.contracts import registry
from core.contracts.fakes import FakeLLMClient
from core.contracts.types import WorkPlan

from conftest import REAL_PORTS, owner_command, post_webhook

PANEL = "https://panel.example.com"
URL_CONSULTAS = "/api/ulisao/consultas/"
ORIGIN = "https://estudio.example"
NOTION = "https://api.notion.com/v1"

DB_PORTS = {
    **REAL_PORTS,
    "personal_context": "apps.estudio.adapters.DbPersonalContext",
    "personal_writer": "apps.estudio.adapters.DbPersonalContext",
    "work_plan_writer": "apps.estudio.adapters.DbWorkPlanWriter",
}


@pytest.fixture
def mundo(real_ports, http_mock, telegram, settings):
    """Telegram real mockeado + adaptadores de la base en el registry (equivale a `PERSONAL_BACKEND=db`)."""
    settings.JARVIS_PORTS = dict(DB_PORTS)
    settings.PERSONAL_BACKEND = "db"
    settings.PANEL_BASE_URL = PANEL
    settings.ADMIN_VIA_TUNNEL = False
    settings.CONSULTAS_ORIGINS = [ORIGIN]
    settings.CONSULTAS_MAX_POR_IP_HORA = 50
    settings.PLANES_MAX_POR_DIA = 10
    registry.reset()
    return real_ports


@pytest.fixture
def panel(db):
    c = Client()
    c.force_login(get_user_model().objects.create_user("ulises", password="x", is_staff=True))
    return c


def textos(telegram) -> list[str]:
    return [p["text"] for p in telegram.of("sendMessage")]


class SinNotion:
    """Notion vacío: el brief se arma solo con lo que hay en la base."""

    def today_items(self):
        return []

    def week_deadlines(self):
        return []

    def clear_cache(self):
        pass


# --- el registry apunta a la base -----------------------------------------------------------


def test_el_registry_usa_los_adaptadores_de_la_base(mundo):
    assert isinstance(registry.get_personal_context(), DbPersonalContext)
    assert isinstance(registry.get_personal_writer(), DbPersonalContext)
    assert isinstance(registry.get_work_plan_writer(), DbWorkPlanWriter)


# --- bot: lenguaje natural -> Idea -> panel -------------------------------------------------


def test_el_bot_anota_una_idea_y_aparece_en_el_panel(mundo, telegram, panel):
    llm = FakeLLMClient(responses=[json.dumps({"intencion": "idea", "titulo": "Landing para veterinarias", "fecha": None})])
    with registry.override("llm_client", llm):
        r = post_webhook(Client(), owner_command("se me ocurrió una landing para veterinarias"))
    assert r.status_code == 200

    idea = Idea.objects.get()
    assert idea.titulo == "Landing para veterinarias" and idea.notion_page_id is None
    assert any("Anotado en Ideas" in t and "Landing para veterinarias" in t for t in textos(telegram))

    resp = panel.get("/panel/ideas/")
    assert resp.status_code == 200 and "Landing para veterinarias" in resp.content.decode()


def test_el_bot_anota_un_recordatorio_y_aparece_en_la_agenda(mundo, telegram, panel):
    llm = FakeLLMClient(responses=[json.dumps({"intencion": "recordatorio", "titulo": "Llamar al contador", "fecha": "2026-10-28"})])
    with freeze_time("2026-10-27 15:00:00"), registry.override("llm_client", llm):
        post_webhook(Client(), owner_command("recordame llamar al contador mañana"))
    html = panel.get("/panel/agenda/", {"semana": "2026-10-26"}).content.decode()
    assert "Llamar al contador" in html


# --- consulta -> DbWorkPlanWriter -> PlanTrabajo -> URL del panel en el aviso ---------------


def test_consulta_genera_plan_en_la_base_y_el_aviso_trae_la_url_del_panel(
    mundo, telegram, panel, django_capture_on_commit_callbacks
):
    fake = FakeLLMClient(
        work_plans=[WorkPlan(markdown="# Plan\n\n## Resumen\n\nTexto del plan.", titulo="Plan — Panadería Sol — Sitio web", model="sonnet", usd=0.05)]
    )
    payload = {
        "nombre": "Ana", "negocio": "Panadería Sol", "necesidad": "web", "detalle": "Quiero una web con catálogo",
        "contacto": "+54 9 3472 555555", "horario": "tardes", "canal": "web-chat",
        "pagina": "https://estudio.example/", "creado": "2026-10-21T12:00:00Z",
    }
    with registry.override("llm_client", fake), django_capture_on_commit_callbacks(execute=True):
        r = Client().post(URL_CONSULTAS, data=json.dumps(payload), content_type="application/json",
                          REMOTE_ADDR="1.2.3.4", HTTP_ORIGIN=ORIGIN)
    assert r.status_code == 201

    c = Consulta.objects.get(pk=r.json()["id"])
    plan = PlanTrabajo.objects.get()
    url = f"{PANEL}/panel/consultas/planes/{plan.pk}/"
    assert plan.consulta == c and plan.estado == "nuevo" and plan.markdown.startswith("# Plan")
    assert c.estado == "plan_listo" and c.plan_url == url

    primero, segundo = textos(telegram)
    assert primero.startswith("📩 Consulta nueva de la web")
    assert segundo.startswith("✅ Plan listo") and url in segundo

    resp = panel.get(f"/panel/consultas/planes/{plan.pk}/")
    assert resp.status_code == 200 and "Texto del plan." in resp.content.decode()
    detalle = panel.get(f"/panel/consultas/{c.pk}/")
    assert detalle.status_code == 200 and "Panadería Sol" in detalle.content.decode()


# --- brief diario con tareas de la base -----------------------------------------------------


@freeze_time("2026-10-27 12:00:00")
def test_el_brief_incluye_una_tarea_con_vencimiento_hoy(mundo, telegram):
    from apps.bot.tasks import daily_brief

    ahora = datetime(2026, 10, 27, 12, 0, tzinfo=dt_timezone.utc)  # 09:00 en Córdoba
    hoy = ahora.astimezone(DbPersonalContext(notion=SinNotion()).tz).date()
    Tarea.objects.create(titulo="Entregar contrato a Ana", fecha=hoy)
    Tarea.objects.create(titulo="Ya hecha", fecha=hoy, estado="hecha")
    Tarea.objects.create(titulo="Para la semana", fecha=hoy + timedelta(days=3))

    llm = FakeLLMClient(responses=["- Hoy: un contrato por entregar"])
    contexto = DbPersonalContext(notion=SinNotion())
    with registry.override("personal_context", contexto), registry.override("llm_client", llm):
        daily_brief.delay().get()

    brief = textos(telegram)[-1]
    assert "Entregar contrato a Ana" in brief and "Para la semana" in brief
    assert "Ya hecha" not in brief
    assert brief.index("Entregar contrato a Ana") < brief.index("Para la semana")


# --- importador con respx: crea filas y es idempotente --------------------------------------


def _pagina(n: int, **props: Any) -> dict[str, Any]:
    pid = f"{n:032x}"
    return {
        "object": "page", "id": f"{pid[:8]}-{pid[8:12]}-{pid[12:16]}-{pid[16:20]}-{pid[20:]}", "archived": False,
        "created_time": "2026-09-01T12:00:00.000Z", "url": f"https://www.notion.so/{pid}", "properties": props,
    }


def test_importar_notion_crea_filas_y_es_idempotente(mundo, http_mock, settings, panel):
    settings.NOTION_TOKEN = "secret_e2e"
    settings.NOTION_IMPORT_DBS = {"Ideas": "c" * 32, "Trabajo": "a" * 32}
    titulo = lambda t: {"type": "title", "title": [{"plain_text": t}]}  # noqa: E731
    http_mock.post(f"{NOTION}/databases/{'c' * 32}/query").mock(return_value=httpx.Response(200, json={
        "results": [_pagina(1, Idea=titulo("Sorteo en Instagram")), _pagina(2, Idea=titulo("Bot de turnos"))],
        "has_more": False, "next_cursor": None}))
    http_mock.post(f"{NOTION}/databases/{'a' * 32}/query").mock(return_value=httpx.Response(200, json={
        "results": [_pagina(3, Tarea=titulo("Facturar"), Fecha={"type": "date", "date": {"start": "2026-10-05", "end": None}},
                            Estado={"type": "status", "status": {"name": "Not started"}})],
        "has_more": False, "next_cursor": None}))

    call_command("importar_notion", "--solo", "Ideas", "--solo", "Trabajo")
    assert Idea.objects.count() == 2 and Tarea.objects.count() == 1
    assert all(i.notion_page_id for i in Idea.objects.all())

    Idea.objects.filter(titulo="Sorteo en Instagram").update(titulo="Editada en el panel")
    call_command("importar_notion", "--solo", "Ideas", "--solo", "Trabajo")
    assert Idea.objects.count() == 2 and Tarea.objects.count() == 1
    assert Idea.objects.filter(titulo="Editada en el panel").exists()

    html = panel.get("/panel/ideas/").content.decode()
    assert "Editada en el panel" in html and "Bot de turnos" in html


# --- el panel no sale por el túnel ----------------------------------------------------------


@pytest.mark.parametrize("header", ["HTTP_CF_RAY", "HTTP_CF_CONNECTING_IP"])
@pytest.mark.parametrize("path", ["/panel/", "/panel/ideas/", "/panel/finanzas/"])
def test_panel_por_el_tunel_da_404_incluso_logueado(mundo, panel, header, path):
    assert panel.get(path, **{header: "x"}).status_code == 404
    assert panel.get(path).status_code == 200  # desde la LAN anda


def test_panel_por_el_tunel_anonimo_tambien_404(mundo, client):
    assert client.get("/panel/", HTTP_CF_RAY="x").status_code == 404
    assert client.get("/panel/").status_code == 302  # LAN sin sesión: al login del admin
