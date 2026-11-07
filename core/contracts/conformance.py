"""Suite de conformidad reutilizable: los mismos chequeos para el fake y la
implementación real de cada puerto.

Cada chequeo es una función `check_xxx(impl)` que recibe una instancia **vacía**
(sin datos previos) y hace `assert`. Uso típico (por ejemplo en `apps/leads`)::

    import pytest
    from core.contracts import conformance
    from core.contracts.fakes import FakeLeadRepository
    from apps.leads.repository import DjangoLeadRepository

    @pytest.fixture(params=["fake", "real"])
    def repo(request, db):
        return FakeLeadRepository() if request.param == "fake" else DjangoLeadRepository()

    @pytest.mark.parametrize("check", conformance.LEAD_REPOSITORY_CHECKS, ids=lambda f: f.__name__)
    def test_conformidad(repo, check):
        check(repo)

No depende de pytest ni de Django.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Callable
from zoneinfo import ZoneInfo

from .ports import (
    BatchNotReady,
    CalendarPort,
    CallLog,
    ContractError,
    InstagramNotFound,
    InstagramPhotoStore,
    InstagramPrivate,
    InstagramSource,
    LeadNotFound,
    LeadRepository,
    LLMClient,
    Notifier,
    PersonalContext,
    PersonalWriter,
    PiezaRenderer,
    ServiceBuilder,
    WorkPlanWriter,
)
from .types import (
    AVISO_PLAN_TRUNCADO,
    BrandProfile,
    Button,
    Call,
    Deliverable,
    DeliverableStatus,
    GeneratedContent,
    GeneratedHtml,
    GuionPieza,
    IdeasPropuestas,
    InteractionKind,
    Item,
    LeadScore,
    LeadSource,
    LeadStatus,
    PlaceData,
    ServiceKind,
    WorkPlan,
)

CORDOBA = ZoneInfo("America/Argentina/Cordoba")
Check = Callable[[Any], None]


def make_place(place_id: str = "p1", **kw: Any) -> PlaceData:
    defaults = dict(
        nombre="Ferretería El Tornillo",
        direccion="San Martín 123, Marcos Juárez",
        telefono="03472 42-1234",
        web="",
        rating=4.6,
        user_rating_count=37,
        types=["hardware_store"],
        rubro="ferretería",
        localidad="Marcos Juárez",
    )
    defaults.update(kw)
    return PlaceData(place_id=place_id, **defaults)


# --- LeadRepository -------------------------------------------------------------


def check_repo_protocol(repo: LeadRepository) -> None:
    assert isinstance(repo, LeadRepository)


def check_upsert_roundtrip(repo: LeadRepository) -> None:
    lead = repo.upsert_from_place(make_place())
    assert lead.id is not None
    assert lead.place_id == "p1"
    assert lead.status == LeadStatus.NUEVO
    assert lead.source == LeadSource.PLACES
    assert lead.refreshed_at is not None and lead.refreshed_at.tzinfo is not None
    got = repo.get(lead.id)
    assert got is not None
    assert (got.nombre, got.rubro, got.localidad, got.rating) == (
        "Ferretería El Tornillo",
        "ferretería",
        "Marcos Juárez",
        4.6,
    )
    assert got.maps_url.endswith("place_id:p1")


def check_upsert_is_idempotent_and_keeps_crm_fields(repo: LeadRepository) -> None:
    lead = repo.upsert_from_place(make_place())
    repo.save_score(lead.id, LeadScore(lead.id, 80, "sin web", ServiceKind.LANDING))
    repo.set_status(lead.id, LeadStatus.SUGERIDO)
    again = repo.upsert_from_place(make_place(nombre="Ferretería El Tornillo SRL", rating=4.8))
    assert again.id == lead.id
    got = repo.get(lead.id)
    assert got.nombre == "Ferretería El Tornillo SRL"
    assert got.rating == 4.8
    assert got.status == LeadStatus.SUGERIDO
    assert got.score == 80
    assert got.servicio_sugerido == ServiceKind.LANDING


def check_get_missing_returns_none(repo: LeadRepository) -> None:
    assert repo.get(987654) is None


def check_set_status_and_next_action(repo: LeadRepository) -> None:
    lead = repo.upsert_from_place(make_place())
    when = datetime(2026, 10, 5, 9, 0, tzinfo=CORDOBA)
    updated = repo.set_status(lead.id, LeadStatus.MAS_TARDE, next_action_at=when)
    assert updated.status == LeadStatus.MAS_TARDE
    got = repo.get(lead.id)
    assert got.status == LeadStatus.MAS_TARDE
    assert got.next_action_at == when
    repo.set_status(lead.id, LeadStatus.CONTACTAR)
    assert repo.get(lead.id).next_action_at is None


def check_set_status_missing_raises(repo: LeadRepository) -> None:
    try:
        repo.set_status(987654, LeadStatus.DESCARTADO)
    except LeadNotFound:
        return
    raise AssertionError("set_status con id inexistente tiene que lanzar LeadNotFound")


def check_pending_for_brief(repo: LeadRepository) -> None:
    now = datetime(2026, 10, 1, 8, 0, tzinfo=CORDOBA)
    ids = {}
    for pid, score, status, nxt in [
        ("a", 50, LeadStatus.SUGERIDO, None),
        ("b", 90, LeadStatus.SUGERIDO, None),
        ("c", 99, LeadStatus.DESCARTADO, None),
        ("d", 70, LeadStatus.MAS_TARDE, now - timedelta(days=1)),  # vencido: vuelve
        ("e", 95, LeadStatus.MAS_TARDE, now + timedelta(days=1)),  # todavía no
        ("f", 10, LeadStatus.SUGERIDO, None),
    ]:
        lead = repo.upsert_from_place(make_place(pid, nombre=f"Comercio {pid}"))
        repo.save_score(lead.id, LeadScore(lead.id, score, "x", ServiceKind.LANDING))
        repo.set_status(lead.id, status, next_action_at=nxt)
        ids[lead.id] = pid
    got = [ids[lead.id] for lead in repo.pending_for_brief(3, now=now)]
    assert got == ["b", "d", "a"]
    assert len(repo.pending_for_brief(10, now=now)) == 4


def check_save_score_does_not_change_status(repo: LeadRepository) -> None:
    lead = repo.upsert_from_place(make_place())
    saved = repo.save_score(lead.id, LeadScore(lead.id, 42, "web vieja", ServiceKind.BOT_WHATSAPP))
    assert (saved.score, saved.motivo, saved.servicio_sugerido) == (42, "web vieja", ServiceKind.BOT_WHATSAPP)
    assert repo.get(lead.id).status == LeadStatus.NUEVO


def check_list_by_status(repo: LeadRepository) -> None:
    base = datetime(2026, 10, 1, 9, 0, tzinfo=CORDOBA)
    a = repo.upsert_from_place(make_place("a", nombre="A"))
    b = repo.upsert_from_place(make_place("b", nombre="B"))
    c = repo.upsert_from_place(make_place("c", nombre="C"))
    repo.set_status(a.id, LeadStatus.CONTACTAR, next_action_at=base + timedelta(days=2))
    repo.set_status(b.id, LeadStatus.CONTACTAR, next_action_at=base)
    repo.set_status(c.id, LeadStatus.CONTACTAR)
    assert [lead.id for lead in repo.list_by_status(LeadStatus.CONTACTAR)] == [b.id, a.id, c.id]
    assert repo.list_by_status(LeadStatus.CLIENTE) == []


def check_search(repo: LeadRepository) -> None:
    repo.upsert_from_place(make_place("a", nombre="Veterinaria Patitas"))
    repo.upsert_from_place(make_place("b", nombre="Gimnasio Fuerza"))
    found = repo.search("patitas")
    assert [lead.nombre for lead in found] == ["Veterinaria Patitas"]
    assert repo.search("inexistente") == []


def check_find_by_phone_normalizes(repo: LeadRepository) -> None:
    lead = repo.upsert_from_place(make_place(telefono="03472 42-1234"))
    assert repo.find_by_phone("+54 9 3472 421234").id == lead.id
    assert repo.find_by_phone("3472-421234").id == lead.id
    assert repo.find_by_phone("351 555 0000") is None


def check_create_manual(repo: LeadRepository) -> None:
    lead = repo.create_manual("Panadería Doña Rosa", "+54 9 3472 55-5555", source=LeadSource.VOZ)
    assert lead.place_id is None
    assert lead.status == LeadStatus.CONTACTAR
    assert lead.source == LeadSource.VOZ
    assert repo.get(lead.id).nombre == "Panadería Doña Rosa"
    assert repo.find_by_phone("03472 555555").id == lead.id


def check_stale(repo: LeadRepository) -> None:
    lead = repo.upsert_from_place(make_place())
    repo.create_manual("Sin place_id")
    now = lead.refreshed_at
    assert repo.stale(30, now=now) == []
    assert [x.id for x in repo.stale(30, now=now + timedelta(days=31))] == [lead.id]


def check_interactions_roundtrip(repo: LeadRepository) -> None:
    lead = repo.upsert_from_place(make_place())
    first = repo.add_interaction(lead.id, InteractionKind.NOTA, "le interesa la landing")
    second = repo.add_interaction(lead.id, InteractionKind.CALLBACK, "llamar el jueves", cuando="jueves 19h")
    assert first.id != second.id
    assert first.created_at.tzinfo is not None
    history = repo.interactions(lead.id)
    assert [(i.kind, i.text) for i in history] == [
        (InteractionKind.NOTA, "le interesa la landing"),
        (InteractionKind.CALLBACK, "llamar el jueves"),
    ]
    assert history[1].extra == {"cuando": "jueves 19h"}
    try:
        repo.add_interaction(987654, InteractionKind.NOTA, "x")
    except LeadNotFound:
        pass
    else:
        raise AssertionError("add_interaction con id inexistente tiene que lanzar LeadNotFound")


LEAD_REPOSITORY_CHECKS: list[Check] = [
    check_repo_protocol,
    check_upsert_roundtrip,
    check_upsert_is_idempotent_and_keeps_crm_fields,
    check_get_missing_returns_none,
    check_set_status_and_next_action,
    check_set_status_missing_raises,
    check_pending_for_brief,
    check_save_score_does_not_change_status,
    check_list_by_status,
    check_search,
    check_find_by_phone_normalizes,
    check_create_manual,
    check_stale,
    check_interactions_roundtrip,
]


# Fase 5 (Instagram y perfil de marca): se suman al final a LEAD_REPOSITORY_CHECKS.


def check_set_instagram_normalizes(repo: LeadRepository) -> None:
    lead = repo.upsert_from_place(make_place())
    assert lead.instagram == "" and lead.brand_profile == {}
    saved = repo.set_instagram(lead.id, " @Ferreteria.Tornillo ")
    assert saved.instagram == "ferreteria.tornillo"
    assert repo.get(lead.id).instagram == "ferreteria.tornillo"
    repo.set_instagram(lead.id, "https://www.instagram.com/Otra_Cuenta/?hl=es")
    assert repo.get(lead.id).instagram == "otra_cuenta"


def check_set_instagram_invalid_or_missing(repo: LeadRepository) -> None:
    lead = repo.upsert_from_place(make_place())
    repo.set_instagram(lead.id, "valido")
    for bad in ["", "con espacios", "x" * 31, "ñandu", "instagram.com/p/ABC/"]:
        try:
            repo.set_instagram(lead.id, bad)
        except ContractError:
            pass
        else:
            raise AssertionError(f"set_instagram({bad!r}) tiene que lanzar ContractError")
    assert repo.get(lead.id).instagram == "valido"
    try:
        repo.set_instagram(987654, "valido")
    except LeadNotFound:
        return
    raise AssertionError("set_instagram con id inexistente tiene que lanzar LeadNotFound")


def check_save_brand_profile_roundtrip(repo: LeadRepository) -> None:
    lead = repo.upsert_from_place(make_place())
    perfil = BrandProfile(["#112233"], "fotos de producto", "cercano", ["herramientas"], ["ferretería"], [0, 2])
    saved = repo.save_brand_profile(lead.id, perfil)
    assert saved.brand_profile == perfil.to_dict()
    got = repo.get(lead.id)
    assert BrandProfile.from_dict(got.brand_profile) == perfil
    assert got.status == LeadStatus.NUEVO
    try:
        repo.save_brand_profile(987654, perfil)
    except LeadNotFound:
        return
    raise AssertionError("save_brand_profile con id inexistente tiene que lanzar LeadNotFound")


def check_upsert_keeps_instagram_and_brand(repo: LeadRepository) -> None:
    lead = repo.upsert_from_place(make_place())
    repo.set_instagram(lead.id, "ferre")
    repo.save_brand_profile(lead.id, BrandProfile(["#000000"], "", "formal", [], []))
    repo.upsert_from_place(make_place(nombre="Otro nombre"))
    got = repo.get(lead.id)
    assert got.instagram == "ferre" and got.brand_profile["tono"] == "formal"


LEAD_REPOSITORY_CHECKS += [
    check_set_instagram_normalizes,
    check_set_instagram_invalid_or_missing,
    check_save_brand_profile_roundtrip,
    check_upsert_keeps_instagram_and_brand,
]


# --- LLMClient (con el SDK mockeado en la implementación real) -------------------


def check_llm_protocol(llm: LLMClient) -> None:
    assert isinstance(llm, LLMClient)


def check_llm_complete_returns_text(llm: LLMClient) -> None:
    out = llm.complete("Decí hola", model="haiku", max_tokens=20)
    assert isinstance(out, str) and out


def check_llm_batch_roundtrip(llm: LLMClient) -> None:
    from .types import Lead

    leads = [Lead(id=1, nombre="Sin web", web="", web_check={"exists": False}), Lead(id=2, nombre="Otro")]
    batch_id = llm.score_leads_batch(leads)
    assert isinstance(batch_id, str) and batch_id
    for _ in range(10):
        try:
            scores = llm.collect_batch(batch_id)
            break
        except BatchNotReady:
            continue
    else:
        raise AssertionError("el batch nunca terminó")
    assert {s.lead_id for s in scores} <= {1, 2}
    for s in scores:
        assert isinstance(s, LeadScore) and 0 <= s.score <= 100


def check_llm_generate_content(llm: LLMClient) -> None:
    schema = {"type": "object", "properties": {"nombre": {"type": "string"}}, "required": ["nombre"]}
    out = llm.generate_content(ServiceKind.LANDING, {"nombre": "Ferretería"}, schema)
    assert isinstance(out, GeneratedContent)
    assert isinstance(out.content, dict) and "nombre" in out.content
    assert out.model in ("haiku", "sonnet")


LLM_CLIENT_CHECKS: list[Check] = [
    check_llm_protocol,
    check_llm_complete_returns_text,
    check_llm_batch_roundtrip,
    check_llm_generate_content,
]


def check_llm_analyze_brand(llm: LLMClient) -> None:
    perfil = llm.analyze_brand({"nombre": "Ferretería", "rubro": "ferretería"}, [b"img1", b"img2"])
    assert isinstance(perfil, BrandProfile)
    assert all(len(c) == 7 and c.startswith("#") for c in perfil.paleta)
    assert isinstance(perfil.estilo_fotos, str) and isinstance(perfil.tono, str)
    assert BrandProfile.from_dict(perfil.to_dict()) == perfil


LLM_CLIENT_CHECKS.append(check_llm_analyze_brand)


def check_llm_generate_landing_html(llm: LLMClient) -> None:
    fotos = [("fotos/ig/01.jpg", b"a"), ("fotos/ig/02.jpg", b"b")]
    out = llm.generate_landing_html({"nombre": "Ferretería"}, fotos, [b"ref"])
    assert isinstance(out, GeneratedHtml)
    assert out.model == "sonnet" and out.usd >= 0
    low = out.html.lower()
    assert low.lstrip().startswith("<!doctype html>") and 'lang="es"' in low and "<title>" in low
    assert 'name="robots" content="noindex"' in low
    assert "[COMPLETAR]" not in out.html
    for src, _ in fotos:
        assert f'src="{src}"' in out.html
    assert "http://" not in low and "https://" not in low  # sin recursos externos


LLM_CLIENT_CHECKS.append(check_llm_generate_landing_html)


def check_llm_generate_work_plan(llm: LLMClient) -> None:
    consulta = {
        "nombre": "Ana", "negocio": "Panadería Sol", "necesidad": "web", "detalle": "quiero vender online",
        "contacto": "ana@example.com", "horario": "tardes", "canal": "web", "pagina": "/", "creado": "",
    }
    out = llm.generate_work_plan(consulta)
    assert isinstance(out, WorkPlan)
    assert out.model == "sonnet" and out.usd >= 0
    assert out.titulo.strip() and out.markdown.strip()
    assert isinstance(out.truncado, bool)
    assert not out.truncado or out.markdown.rstrip().endswith(AVISO_PLAN_TRUNCADO)


LLM_CLIENT_CHECKS.append(check_llm_generate_work_plan)


def check_llm_generate_guion(llm: LLMClient) -> None:
    pieza = {
        "idea": "Cinco señales de que necesitás una web", "pilar": "educativo", "formato": "carrusel",
        "objetivo": "guardados", "rubro": "gastronomía", "texto": "", "cta": "Guardalo", "es_demo": False,
    }
    contexto = {"servicios": ["Landing"], "trabajos": [], "assets": []}
    out = llm.generate_guion(pieza, contexto)
    assert isinstance(out, GuionPieza)
    assert out.model == "sonnet" and out.usd >= 0
    assert isinstance(out.data, dict) and out.data.get("formato") in ("reel", "carrusel")


LLM_CLIENT_CHECKS.append(check_llm_generate_guion)


def check_llm_proponer_ideas(llm: LLMClient) -> None:
    from .ideas import validar_idea

    contexto = {
        "piezas": [{"idea": "Cinco señales de que necesitás una web", "formato": "carrusel", "tema": "senales-web"}],
        "ranking": {}, "mezcla": {"explotar": 0.7, "explorar": 0.3},
    }
    out = llm.proponer_ideas(contexto, cantidad=2)
    assert isinstance(out, IdeasPropuestas)
    assert out.model == "haiku" and out.usd >= 0
    assert isinstance(out.ideas, list) and out.ideas
    for idea in out.ideas:
        assert validar_idea(idea) == [], validar_idea(idea)


LLM_CLIENT_CHECKS.append(check_llm_proponer_ideas)


# --- InstagramSource ------------------------------------------------------------


def check_instagram_protocol(source: InstagramSource) -> None:
    assert isinstance(source, InstagramSource)


def check_instagram_not_found(source: InstagramSource) -> None:
    try:
        source.fetch("no.existe.jarvis.zzz")
    except InstagramNotFound:
        return
    raise AssertionError("fetch de un usuario inexistente tiene que lanzar InstagramNotFound")


def check_instagram_invalid_username(source: InstagramSource) -> None:
    try:
        source.fetch("con espacios")
    except ContractError:
        return
    raise AssertionError("fetch de un usuario inválido tiene que lanzar ContractError")


def check_instagram_roundtrip(source: InstagramSource, usuario: str) -> None:
    """`usuario` tiene que ser un perfil público con al menos 3 posts."""
    profile = source.fetch(usuario)
    assert profile.usuario == usuario and len(profile.posts) >= 3
    images = source.download_images(profile)
    assert 0 < len(images) <= 9 and all(isinstance(b, bytes) and b for b in images)
    assert len(source.download_images(profile, max_images=2)) == 2


def check_instagram_private(source: InstagramSource, usuario: str) -> None:
    """`usuario` tiene que ser una cuenta privada."""
    try:
        source.fetch(usuario)
    except InstagramPrivate:
        return
    raise AssertionError("fetch de una cuenta privada tiene que lanzar InstagramPrivate")


# Los que no necesitan datos previos (los de ida y vuelta reciben el usuario).
INSTAGRAM_SOURCE_CHECKS: list[Check] = [
    check_instagram_protocol,
    check_instagram_not_found,
    check_instagram_invalid_username,
]


# --- BrandProfile.fotos_utiles / InstagramPhotoStore (Fase 6) ---------------------


def check_brand_profile_fotos_utiles() -> None:
    assert BrandProfile().fotos_utiles == []
    perfil = BrandProfile(fotos_utiles=[1, 4])
    assert perfil.to_dict()["fotos_utiles"] == [1, 4]
    assert BrandProfile.from_dict(perfil.to_dict()) == perfil
    assert BrandProfile.from_dict({"tono": "x"}).fotos_utiles == []  # perfil viejo sin la clave


def check_photos_roundtrip_and_order(store: InstagramPhotoStore) -> None:
    rel = store.save_instagram_photos(7, [b"uno", b"dos", b"tres"])
    assert len(rel) == 3 and len(set(rel)) == 3 and all(isinstance(p, str) and p for p in rel)
    absolutas = store.instagram_photos(7)
    assert len(absolutas) == 3 and all(isinstance(p, str) and p for p in absolutas)
    # mismo orden: la ruta relativa i es el final de la absoluta i
    for a, r in zip(absolutas, rel):
        assert a.replace("\\", "/").endswith(r.replace("\\", "/"))


def check_photos_replace(store: InstagramPhotoStore) -> None:
    store.save_instagram_photos(7, [b"a", b"b", b"c"])
    rel = store.save_instagram_photos(7, [b"x"])
    assert len(rel) == 1 and len(store.instagram_photos(7)) == 1
    store.save_instagram_photos(7, [])
    assert store.instagram_photos(7) == []


def check_photos_isolated_between_leads(store: InstagramPhotoStore) -> None:
    store.save_instagram_photos(1, [b"a", b"b"])
    store.save_instagram_photos(2, [b"c"])
    assert len(store.instagram_photos(1)) == 2 and len(store.instagram_photos(2)) == 1
    assert not set(store.instagram_photos(1)) & set(store.instagram_photos(2))


def check_photos_empty_and_unknown(store: InstagramPhotoStore) -> None:
    assert store.instagram_photos(123456) == []
    assert store.save_instagram_photos(5, []) == []
    assert store.instagram_photos(5) == []


INSTAGRAM_PHOTO_STORE_CHECKS: list[Check] = [
    check_photos_roundtrip_and_order,
    check_photos_replace,
    check_photos_isolated_between_leads,
    check_photos_empty_and_unknown,
]


# --- Notifier (el test verifica además qué salió por HTTP) -----------------------


def check_notifier_send(notifier: Notifier) -> None:
    assert isinstance(notifier, Notifier)
    buttons = [[Button("Contactar", callback_data="lead:1:contactar"), Button("Maps", url="https://maps.google.com")]]
    msg = notifier.send("Hola *Ulises*", buttons=buttons)
    assert msg.text == "Hola *Ulises*"
    assert msg.buttons == buttons and not msg.urgent


def check_notifier_send_urgent(notifier: Notifier) -> None:
    msg = notifier.send_urgent("Quiere hablar ahora: Ana (Panadería)", call_link="tel:+5493472555555")
    assert msg.urgent and msg.call_link == "tel:+5493472555555"


NOTIFIER_CHECKS: list[Check] = [check_notifier_send, check_notifier_send_urgent]


# --- CalendarPort (franja por defecto lun–vie 18–21 h) --------------------------


def check_calendar_roundtrip(cal: CalendarPort) -> None:
    assert isinstance(cal, CalendarPort)
    monday_19 = datetime(2026, 10, 5, 19, 0, tzinfo=CORDOBA)
    assert cal.is_available(monday_19)
    assert not cal.is_available(datetime(2026, 10, 5, 10, 0, tzinfo=CORDOBA))
    assert not cal.is_available(datetime(2026, 10, 4, 19, 0, tzinfo=CORDOBA))  # domingo
    event_id = cal.create_event("Llamar a Ana", monday_19, 30)
    assert isinstance(event_id, str) and event_id
    assert not cal.is_available(monday_19 + timedelta(minutes=10))
    assert cal.is_available(monday_19 + timedelta(minutes=30))


CALENDAR_CHECKS: list[Check] = [check_calendar_roundtrip]


# --- PersonalContext / PersonalWriter -------------------------------------------


def check_personal_writer_then_context(ctx: Any) -> None:
    """Para implementaciones que son a la vez PersonalContext y PersonalWriter,
    con "hoy" = 2026-10-01 (Córdoba)."""
    assert isinstance(ctx, PersonalContext) and isinstance(ctx, PersonalWriter)
    today = datetime(2026, 10, 1, 15, 0, tzinfo=CORDOBA)
    ctx.add_item("Académico", "Entrega TP", fecha=today + timedelta(days=2))
    item = ctx.add_item("Compromisos y agenda", "Dentista", fecha=today, notas="llevar orden")
    ctx.add_item("Ideas", "Idea sin fecha")
    assert isinstance(item, Item) and item.titulo == "Dentista"
    assert [i.titulo for i in ctx.today_items()] == ["Dentista"]
    assert [i.titulo for i in ctx.week_deadlines()] == ["Entrega TP"]  # hoy no se repite


PERSONAL_CHECKS: list[Check] = [check_personal_writer_then_context]


# --- WorkPlanWriter -------------------------------------------------------------


def check_work_plan_writer_publish(writer: WorkPlanWriter) -> None:
    assert isinstance(writer, WorkPlanWriter)
    url = writer.publish("Plan — Panadería — web", "# Plan\n\n- paso", propiedades={"Estado": "nuevo"})
    assert isinstance(url, str) and url.startswith("https://")
    assert writer.publish("Otro plan", "# Otro") != url  # cada publicación es una página nueva


WORK_PLAN_WRITER_CHECKS: list[Check] = [check_work_plan_writer_publish]


# --- PiezaRenderer --------------------------------------------------------------


def check_pieza_renderer_render(renderer: PiezaRenderer) -> None:
    from .fakes import minimal_guion

    assert isinstance(renderer, PiezaRenderer)
    guion = minimal_guion()
    rutas = renderer.render(guion, "marketing/piezas/conf-1")
    assert rutas == [f"marketing/piezas/conf-1/{i:02d}.png" for i in (1, 2, 3)]


PIEZA_RENDERER_CHECKS: list[Check] = [check_pieza_renderer_render]


# --- CallLog --------------------------------------------------------------------


def _call(vapi_id: str, minutes_ago: int, **kw: Any) -> Call:
    created = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc) - timedelta(minutes=minutes_ago)
    return Call(id=0, vapi_call_id=vapi_id, duracion_seg=120, costo_usd=Decimal("0.21"), created_at=created, **kw)


def check_call_log_roundtrip(log: CallLog) -> None:
    assert isinstance(log, CallLog)
    first = log.record(_call("v1", 30, resultado="info"))
    log.record(_call("v2", 20, callback_pendiente=True))
    log.record(_call("v3", 10))
    again = log.record(_call("v1", 30, resultado="quiere_hablar"))
    assert again.id == first.id
    recent = log.recent(2)
    assert [c.vapi_call_id for c in recent] == ["v3", "v2"]
    assert isinstance(recent[0].costo_usd, Decimal)
    assert [c.vapi_call_id for c in log.pending_callbacks()] == ["v2"]
    assert [c.resultado for c in log.recent(10) if c.vapi_call_id == "v1"] == ["quiere_hablar"]


CALL_LOG_CHECKS: list[Check] = [check_call_log_roundtrip]


# --- ServiceBuilder -------------------------------------------------------------


def check_service_builder_roundtrip(builder: ServiceBuilder, lead_id: int) -> None:
    """`lead_id` tiene que existir en el repositorio que usa el builder."""
    assert isinstance(builder, ServiceBuilder)
    assert isinstance(builder.estimate_usd(ServiceKind.LANDING), Decimal)
    deliverable = builder.build(ServiceKind.LANDING, lead_id)
    assert isinstance(deliverable, Deliverable)
    assert deliverable.lead_id == lead_id and deliverable.kind == ServiceKind.LANDING
    assert deliverable.estado == DeliverableStatus.BORRADOR
    assert deliverable.preview_url.startswith("https://")
