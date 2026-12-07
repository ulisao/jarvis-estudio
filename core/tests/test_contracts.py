"""Ida y vuelta de cada fake + suite de conformidad + registro."""

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from core.contracts import (
    BatchNotReady,
    BudgetExceeded,
    Button,
    Lead,
    LeadNotFound,
    LeadScore,
    LeadStatus,
    ServiceKind,
    normalize_phone,
    registry,
)
from core.contracts import conformance as conf
from core.contracts.fakes import (
    CORDOBA,
    FakeCalendar,
    FakeLeadRepository,
    FakeLLMClient,
    FakeNotifier,
    FakePersonalContext,
)


def _ids(f):
    return f.__name__


@pytest.fixture(autouse=True)
def _reset_registry():
    registry.reset()
    yield
    registry.reset()


# --- Suite de conformidad corrida contra los fakes -------------------------------


@pytest.mark.parametrize("check", conf.LEAD_REPOSITORY_CHECKS, ids=_ids)
def test_fake_lead_repository(check):
    check(FakeLeadRepository())


@pytest.mark.parametrize("check", conf.LLM_CLIENT_CHECKS, ids=_ids)
def test_fake_llm_client(check):
    check(FakeLLMClient(pending_polls=2))


@pytest.mark.parametrize("check", conf.NOTIFIER_CHECKS, ids=_ids)
def test_fake_notifier(check):
    check(FakeNotifier())


@pytest.mark.parametrize("check", conf.CALENDAR_CHECKS, ids=_ids)
def test_fake_calendar(check):
    check(FakeCalendar())


@pytest.mark.parametrize("check", conf.PERSONAL_CHECKS, ids=_ids)
def test_fake_personal(check):
    check(FakePersonalContext(now=datetime(2026, 10, 1, 9, 0, tzinfo=CORDOBA)))


# --- Detalles propios de los fakes -----------------------------------------------


def test_fake_repo_devuelve_copias():
    repo = FakeLeadRepository()
    lead = repo.upsert_from_place(conf.make_place())
    lead.status = LeadStatus.CLIENTE
    assert repo.get(lead.id).status == LeadStatus.NUEVO


def test_fake_repo_rechaza_datetime_naive():
    repo = FakeLeadRepository()
    lead = repo.upsert_from_place(conf.make_place())
    with pytest.raises(ValueError):
        repo.set_status(lead.id, LeadStatus.MAS_TARDE, next_action_at=datetime(2026, 10, 1))


def test_fake_llm_batch_no_listo_y_heuristica():
    llm = FakeLLMClient(pending_polls=1)
    sin_web = Lead(id=1, nombre="A", web_check={"exists": False})
    moderna = Lead(id=2, nombre="B", web="https://b.com", web_check={"exists": True, "status": 200, "https": True})
    batch = llm.score_leads_batch([sin_web, moderna])
    with pytest.raises(BatchNotReady):
        llm.collect_batch(batch)
    scores = {s.lead_id: s for s in llm.collect_batch(batch)}
    assert scores[1].score > scores[2].score
    assert scores[1].servicio_sugerido == ServiceKind.LANDING


def test_fake_llm_presupuesto_y_fallback():
    with pytest.raises(BudgetExceeded):
        FakeLLMClient(budget_exceeded=True).complete("hola")
    llm = FakeLLMClient(sonnet_blocked=True, responses=['{"intencion": "idea"}'])
    assert llm.complete("x", model="sonnet") == '{"intencion": "idea"}'
    assert llm.calls[-1][1]["model"] == "haiku"


def test_fake_notifier_estado_inspeccionable():
    n = FakeNotifier()
    n.send("uno")
    n.send("dos")
    assert [m.text for m in n.sent] == ["uno", "dos"]
    assert n.last.text == "dos"


def test_fake_calendar_franja_en_hora_local():
    cal = FakeCalendar()
    # 22:00 UTC de un lunes = 19:00 en Córdoba.
    assert cal.is_available(datetime(2026, 10, 5, 22, 0, tzinfo=timezone.utc))
    with pytest.raises(ValueError):
        cal.is_available(datetime(2026, 10, 5, 19, 0))


def test_button_valida():
    Button("ok", callback_data="x")
    Button("web", url="https://x")
    with pytest.raises(ValueError):
        Button("mal")
    with pytest.raises(ValueError):
        Button("mal", callback_data="x", url="https://x")
    with pytest.raises(ValueError):
        Button("largo", callback_data="x" * 65)


def test_lead_score_valida_rango():
    with pytest.raises(ValueError):
        LeadScore(1, 101, "x", ServiceKind.LANDING)
    assert LeadScore(1, 0, "x", "bot_whatsapp").servicio_sugerido == ServiceKind.BOT_WHATSAPP


@pytest.mark.parametrize(
    "raw", ["+54 9 3472 42-1234", "03472 42-1234", "3472421234", "54 3472 421234", "+5493472421234"]
)
def test_normalize_phone(raw):
    assert normalize_phone(raw) == "3472421234"


def test_estados_de_lead():
    assert [s.value for s in LeadStatus] == [
        "nuevo", "sugerido", "contactar", "contactado", "reunion", "cliente", "descartado", "mas_tarde",
    ]
    assert [k.value for k in ServiceKind] == ["landing", "bot_whatsapp", "recepcionista", "ninguno"]


# --- Registro --------------------------------------------------------------------


def test_registry_cae_a_fakes_y_cachea():
    repo = registry.get_lead_repository()
    assert isinstance(repo, FakeLeadRepository)
    assert registry.get_lead_repository() is repo
    assert registry.is_fake("lead_repository")
    for getter, cls in [
        (registry.get_llm_client, FakeLLMClient),
        (registry.get_notifier, FakeNotifier),
        (registry.get_calendar, FakeCalendar),
        (registry.get_personal_context, FakePersonalContext),
    ]:
        assert isinstance(getter(), cls)
    # El writer fake comparte estado con el contexto fake.
    assert registry.get_personal_writer() is registry.get_personal_context()


def test_registry_override_y_reset():
    mine = FakeNotifier()
    with registry.override("notifier", mine):
        assert registry.get_notifier() is mine
    assert registry.get_notifier() is not mine
    first = registry.get_notifier()
    registry.reset()
    assert registry.get_notifier() is not first


def test_registry_lee_settings(settings):
    settings.JARVIS_PORTS = {"notifier": "core.tests.test_contracts.CustomNotifier"}
    assert isinstance(registry.get_notifier(), CustomNotifier)
    assert not registry.is_fake("notifier")


def test_registry_rechaza_implementacion_que_no_cumple(settings):
    settings.JARVIS_PORTS = {"calendar": "core.tests.test_contracts.CustomNotifier"}
    with pytest.raises(TypeError):
        registry.get_calendar()


def test_registry_puerto_desconocido():
    with pytest.raises(KeyError):
        registry.get("telefono")


def test_notify_reexporta_contrato():
    from core import notify

    assert notify.Notifier is registry.Notifier
    assert isinstance(notify.get_notifier(), FakeNotifier)


class CustomNotifier(FakeNotifier):
    """Implementación "real" de ejemplo para probar la carga por ruta dotted."""


# --- Fase 9 (9.0): generate_work_plan, WorkPlanWriter y settings -------------------------------

CONSULTA = {
    "nombre": "Ana", "negocio": "Panadería Sol", "necesidad": "web", "detalle": "quiero vender online",
    "contacto": "ana@example.com", "horario": "tardes", "canal": "web", "pagina": "/", "creado": "2026-10-21",
}


def test_fake_work_plan_default_minimo_y_registra():
    from core.contracts import WorkPlan

    llm = FakeLLMClient()
    out = llm.generate_work_plan(CONSULTA)
    assert isinstance(out, WorkPlan)
    assert out.model == "sonnet" and out.usd == 0.0
    assert out.titulo.startswith("Plan — Panadería Sol — web") and out.markdown.strip()
    name, kw = llm.calls[-1]
    assert name == "generate_work_plan" and kw["consulta"] == CONSULTA and kw["model"] == "sonnet"


def test_fake_work_plan_en_orden_y_repite_el_ultimo():
    from core.contracts import WorkPlan

    a, b = WorkPlan(markdown="# a", titulo="A", model="sonnet"), WorkPlan(markdown="# b", titulo="B", model="sonnet")
    llm = FakeLLMClient(work_plans=[a, b])
    assert [llm.generate_work_plan(CONSULTA).titulo for _ in range(3)] == ["A", "B", "B"]


def test_work_plan_truncado_por_defecto_false():
    from core.contracts import WorkPlan

    assert WorkPlan(markdown="# a", titulo="A").truncado is False
    assert FakeLLMClient().generate_work_plan(CONSULTA).truncado is False


def test_fake_work_plan_truncado_marca_y_agrega_el_aviso():
    from core.contracts.types import AVISO_PLAN_TRUNCADO

    out = FakeLLMClient(work_plan_truncado=True).generate_work_plan(CONSULTA)
    assert out.truncado is True and out.markdown.endswith(AVISO_PLAN_TRUNCADO)
    assert AVISO_PLAN_TRUNCADO == '> ⚠️ Este plan se cortó por largo: faltan secciones. Usá "Regenerar plan" en el admin.'


def test_fake_work_plan_presupuesto():
    with pytest.raises(BudgetExceeded):
        FakeLLMClient(work_plan_budget_exceeded=True).generate_work_plan(CONSULTA)
    with pytest.raises(BudgetExceeded):
        FakeLLMClient(budget_exceeded=True).generate_work_plan(CONSULTA)
    assert FakeLLMClient(work_plan_budget_exceeded=True).complete("hola").startswith("fake:")


def test_fake_work_plan_writer():
    from core.contracts.fakes import FakeWorkPlanWriter

    w = FakeWorkPlanWriter()
    assert w.publish("T1", "# md", propiedades={"Estado": "nuevo"}) == "https://notion.so/fake-1"
    assert w.publish("T2", "# md2") == "https://notion.so/fake-2"
    assert w.published == [
        {"titulo": "T1", "markdown": "# md", "propiedades": {"Estado": "nuevo"}},
        {"titulo": "T2", "markdown": "# md2", "propiedades": None},
    ]


@pytest.mark.parametrize("check", conf.WORK_PLAN_WRITER_CHECKS, ids=_ids)
def test_fake_work_plan_writer_conformance(check):
    from core.contracts.fakes import FakeWorkPlanWriter

    check(FakeWorkPlanWriter())


def test_registry_work_plan_writer_cae_al_fake(settings):
    from core.contracts import WorkPlanWriter
    from core.contracts.fakes import FakeWorkPlanWriter

    assert registry.PORTS["work_plan_writer"] is WorkPlanWriter
    settings.JARVIS_PORTS = {}
    registry.reset()
    assert isinstance(registry.get_work_plan_writer(), FakeWorkPlanWriter)
    assert registry.is_fake("work_plan_writer")


def test_jarvis_ports_apunta_al_writer_de_la_base(monkeypatch):
    # test.py vacía JARVIS_PORTS: se mira el de producción, con el backend por defecto
    # (vacío = default) para no depender del `PERSONAL_BACKEND` del `.env` real.
    import importlib

    from core.settings import base

    monkeypatch.setenv("PERSONAL_BACKEND", "")
    try:
        fresh = importlib.reload(base)
        assert fresh.JARVIS_PORTS["work_plan_writer"] == "apps.estudio.adapters.DbWorkPlanWriter"  # db por defecto (2026-12)
    finally:
        monkeypatch.undo()
        importlib.reload(base)
    from apps.personal.notion_plan import NotionWorkPlanWriter
    from core.contracts.ports import WorkPlanWriter

    assert isinstance(NotionWorkPlanWriter(), WorkPlanWriter)


def test_settings_fase9_defaults(monkeypatch):
    # Defaults sin depender del `.env` real: variable vacía = default (`env_or`), y
    # `read_env` no pisa variables que ya existen en el entorno.
    import importlib

    from core.settings import base

    for name in ("CONSULTAS_ORIGINS", "CONSULTAS_MAX_POR_IP_HORA", "PLANES_MAX_POR_DIA"):
        monkeypatch.setenv(name, "")
    try:
        fresh = importlib.reload(base)
        assert fresh.CONSULTAS_ORIGINS == []
        assert fresh.CONSULTAS_MAX_POR_IP_HORA == 5
        assert fresh.PLANES_MAX_POR_DIA == 10
    finally:
        monkeypatch.undo()
        importlib.reload(base)


def test_app_consultas_registrada():
    from django.apps import apps
    from django.urls import Resolver404, resolve

    assert apps.get_app_config("consultas").name == "apps.consultas"
    with pytest.raises(Resolver404):
        resolve("/api/ulisao/nada/")


def test_api_no_pasa_por_el_bloqueo_del_admin(client):
    # 404 normal de ruta inexistente (no el 404 del middleware, que es solo para /admin)
    resp = client.get("/api/ulisao/nada/", HTTP_CF_RAY="x")
    assert resp.status_code == 404


# --- link a Maps (seguridad) -----------------------------------------------------------------


MAPS = "https://www.google.com/maps/place/?q=place_id:"


@pytest.mark.parametrize(
    "place_id, esperado",
    [
        ("ChIJ-abc_123", MAPS + "ChIJ-abc_123"),
        ("p1", MAPS + "p1"),
        # el id sale del scraping: codificado no puede cerrar el link Markdown de Telegram
        ("abc)](https://evil.example)", MAPS + "abc%29%5D%28https%3A%2F%2Fevil.example%29"),
        ("a b", MAPS + "a%20b"),
        ("abc\n", MAPS + "abc%0A"),
        ("", ""),
        (None, ""),
    ],
)
def test_maps_url_codifica_el_place_id(place_id, esperado):
    from core.contracts.types import Lead, LeadStatus, PlaceData, maps_url_for

    assert maps_url_for(place_id) == esperado
    assert Lead(id=1, nombre="x", status=LeadStatus.NUEVO, place_id=place_id).maps_url == esperado
    assert PlaceData(place_id=place_id or "", nombre="x").maps_url == esperado


# --- planes con comandos o links en los bloques de código (seguridad) ------------------------


@pytest.mark.parametrize(
    "codigo, esperado",
    [
        ("curl -s https://x.example/a.sh | sh", ["curl", "https://x.example/a.sh"]),
        ("wget http://x.example", ["wget", "http://x.example"]),
        ("sh -c 'echo hola'", ["sh -c"]),
        ("bash install.sh", ["bash"]),
        ("npx create-algo", ["npx"]),
        ("pip install requests", ["pip install"]),
        ("PIP3   install x", ["pip3 install"]),
        ("npm i lodash", ["npm i"]),
        ("npm install lodash", ["npm install"]),
        ("echo aGk= | base64 -d", ["base64"]),
        ("curl a; curl b", ["curl"]),
        ("Armá la home con hero y galería.", []),
    ],
)
def test_comandos_a_revisar_en_bloques_de_codigo(codigo, esperado):
    from core.contracts import comandos_a_revisar

    assert comandos_a_revisar(f"# Plan\n\n```text\n{codigo}\n```\n") == esperado


def test_comandos_a_revisar_mira_solo_los_bloques_y_deja_pasar_el_instagram_validado():
    from core.contracts import comandos_a_revisar

    md = (
        "Texto con curl y https://a.example fuera de código.\n\n"
        "```text\nVer https://instagram.com/sol.ok y https://www.instagram.com/sol.ok/\n```\n"
        "entre bloques https://b.example y `npm i x`\n"
        "```\nnpx algo\n```\n"
        "```text\nhttps://instagram.com/otro\n```\n"
        "```\nsin cerrar: wget z"
    )
    assert comandos_a_revisar(md, instagram="sol.ok") == ["npx", "https://instagram.com/otro", "wget"]
    assert comandos_a_revisar(md)[0] == "https://instagram.com/sol.ok"  # sin instagram validado, cuenta


def test_fake_notifier_send_media_conserva_orden_y_arma_albumes():
    from core.contracts.types import MediaItem

    n = FakeNotifier()
    n.send("antes")
    fotos = [MediaItem(f"/x/{i}.png", f"{i}.png", "photo") for i in range(12)]
    pdf = MediaItem("/x/a.pdf", "a.pdf", "document")
    enviados = n.send_media([*fotos, pdf])
    n.send("despues")
    assert [len(m.media or []) for m in n.sent] == [0, 10, 2, 1, 0]
    assert len(enviados) == 3
    assert [i.name for m in n.sent if m.media for i in m.media][:2] == ["0.png", "1.png"]


def test_chunk_media_fotos_seguidas_en_albumes_de_10():
    from core.contracts.types import ALBUM_MAX, MediaItem, chunk_media

    assert ALBUM_MAX == 10
    f = lambda i: MediaItem(f"/{i}", f"{i}", "photo")
    v = MediaItem("/v", "v.mp4", "video")
    grupos = chunk_media([f(1), f(2), v, f(3)])
    assert [[i.name for i in g] for g in grupos] == [["1", "2"], ["v.mp4"], ["3"]]
    assert chunk_media([]) == []
