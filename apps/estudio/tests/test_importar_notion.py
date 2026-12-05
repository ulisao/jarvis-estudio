"""11.E3 — `manage.py importar_notion` con respuestas de Notion simuladas (cero HTTP real)."""

from datetime import date, datetime, time
from decimal import Decimal
from io import StringIO
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.consultas.models import Consulta
from apps.estudio import importer
from apps.estudio.models import Compromiso, Contacto, Idea, Movimiento, PiezaContenido, PlanTrabajo, Proyecto, Tarea

pytestmark = pytest.mark.django_db
CORDOBA = ZoneInfo("America/Argentina/Cordoba")
API = "https://api.notion.com/v1"

DBS = {
    "Trabajo": "a" * 32,
    "Compromisos y agenda": "b" * 32,
    "Ideas": "c" * 32,
    "Proyectos personales": "d" * 32,
    "Contactos": "e" * 32,
    "Finanzas": "f" * 32,
    "Planes": "1" * 32,
    "Contenido": "2" * 32,
}


@pytest.fixture(autouse=True)
def _cfg(settings):
    settings.NOTION_TOKEN = "secret_test_token"
    settings.NOTION_IMPORT_DBS = DBS


@pytest.fixture
def notion():
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as mock:
        yield mock


# --- builders de páginas ---------------------------------------------------------


def title(text):
    return {"type": "title", "title": [{"plain_text": text}]}


def rich(text):
    return {"type": "rich_text", "rich_text": [{"plain_text": text}] if text else []}


def select(name):
    return {"type": "select", "select": {"name": name} if name else None}


def status(name):
    return {"type": "status", "status": {"name": name}}


def date_prop(start):
    return {"type": "date", "date": {"start": start, "end": None} if start else None}


def number(n):
    return {"type": "number", "number": n}


def checkbox(v):
    return {"type": "checkbox", "checkbox": v}


def url_prop(u):
    return {"type": "url", "url": u}


def page(page_id, **props):
    created = props.pop("_created", "2026-09-01T12:00:00.000Z")
    return {
        "object": "page",
        "id": page_id,
        "archived": False,
        "created_time": created,
        "url": f"https://www.notion.so/{page_id.replace('-', '')}",
        "properties": props,
    }


def pid(n):
    """Id de página con guiones, como lo manda Notion."""
    h = f"{n:032x}"
    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"


def raw(n):
    return pid(n).replace("-", "")


def serve(mock, base, pages, **extra):
    mock.post(f"{API}/databases/{DBS[base]}/query").mock(
        return_value=httpx.Response(200, json={"results": pages, "has_more": False, "next_cursor": None})
    )


def run(*args):
    out = StringIO()
    call_command("importar_notion", *args, stdout=out)
    return out.getvalue()


# --- mapeo por base ----------------------------------------------------------------


def test_trabajo_a_tareas(notion):
    serve(
        notion,
        "Trabajo",
        [
            page(pid(1), Tarea=title("Entregar web"), Fecha=date_prop("2026-10-03T09:30:00.000-03:00"),
                 Estado=status("In progress"), Lugar=select("Oficina"), Notas=rich("urgente")),
            page(pid(2), Tarea=title("Facturar"), Fecha=date_prop("2026-10-05"), Estado=status("Not started")),
            page(pid(3), Tarea=title("Cerrar mes"), Fecha=date_prop(None), Estado=status("Done")),
            page(pid(4), Tarea=title(""), Estado=status("Done")),
        ],
    )
    out = run("--solo", "Trabajo")
    entregar, facturar, cerrar, sin_titulo = Tarea.objects.order_by("notion_page_id")
    assert (entregar.titulo, entregar.fecha, entregar.hora, entregar.estado) == (
        "Entregar web", date(2026, 10, 3), time(9, 30), "en_curso",
    )
    assert (entregar.lugar, entregar.notas, entregar.notion_page_id) == ("Oficina", "urgente", raw(1))
    assert (facturar.fecha, facturar.hora, facturar.estado) == (date(2026, 10, 5), None, "pendiente")
    assert (cerrar.fecha, cerrar.estado) == (None, "hecha")
    assert sin_titulo.titulo == "(sin título)"
    assert "Trabajo: 4 leídas, 4 creadas, 0 ya existían, 0 omitidas" in out


def test_trabajo_convierte_la_hora_a_cordoba(notion):
    serve(notion, "Trabajo", [page(pid(1), Tarea=title("x"), Fecha=date_prop("2026-10-03T15:00:00.000Z"))])
    run("--solo", "Trabajo")
    t = Tarea.objects.get()
    assert (t.fecha, t.hora) == (date(2026, 10, 3), time(12, 0))


def test_compromisos(notion):
    serve(
        notion,
        "Compromisos y agenda",
        [
            page(pid(1), Evento=title("Dentista"), Fecha=date_prop("2026-10-01T16:00:00.000-03:00")),
            page(pid(2), Evento=title("Feriado"), Fecha=date_prop("2026-10-12")),
            page(pid(3), Evento=title("Sin fecha"), Fecha=date_prop(None)),
        ],
    )
    out = run("--solo", "Compromisos y agenda")
    dentista, feriado = Compromiso.objects.order_by("inicio")
    assert dentista.inicio == datetime(2026, 10, 1, 16, tzinfo=CORDOBA) and not dentista.todo_el_dia
    assert feriado.inicio == datetime(2026, 10, 12, 0, tzinfo=CORDOBA) and feriado.todo_el_dia
    assert "Compromisos y agenda: 3 leídas, 2 creadas, 0 ya existían, 1 omitidas" in out


def test_ideas(notion):
    serve(notion, "Ideas", [page(pid(1), Idea=title("Sorteo"), _created="2026-08-15T10:00:00.000Z")])
    run("--solo", "Ideas")
    idea = Idea.objects.get()
    assert idea.titulo == "Sorteo" and idea.notion_page_id == raw(1)
    assert idea.creada == datetime(2026, 8, 15, 10, 0, tzinfo=ZoneInfo("UTC"))


def test_ideas_con_notas_y_area(notion):
    serve(notion, "Ideas", [page(pid(1), Idea=title("Presupuestos"), Notas=rich("Embudo completo"), Area=select("General"))])
    run("--solo", "Ideas")
    idea = Idea.objects.get()
    assert idea.notas == "Embudo completo" and idea.etiqueta == "General"


def test_proyectos(notion):
    serve(
        notion,
        "Proyectos personales",
        [
            page(pid(1), Proyecto=title("Jarvis"), Area=select("Estudio"), Estado=status("In progress"),
                 **{"Proximo paso": rich("Panel"), "Notas": rich("n")}),
            page(pid(2), Proyecto=title("Viejo"), Estado=status("Done")),
            page(pid(3), Proyecto=title("Raro"), Estado=status("Otro")),
        ],
    )
    run("--solo", "Proyectos personales")
    jarvis, viejo, raro = Proyecto.objects.order_by("notion_page_id")
    assert (jarvis.area, jarvis.estado, jarvis.proximo_paso, jarvis.notas) == ("Estudio", "activo", "Panel", "n")
    assert (viejo.estado, raro.estado) == ("hecho", "idea")


def test_contactos(notion):
    serve(
        notion,
        "Contactos",
        [page(pid(1), Nombre=title("Ana"), Relacion=rich("Cliente"), Cumpleanos=date_prop("1990-05-17"),
              Notas=rich("n"))],
    )
    run("--solo", "Contactos")
    c = Contacto.objects.get()
    assert (c.nombre, c.relacion, c.cumpleanos, c.notas) == ("Ana", "Cliente", date(1990, 5, 17), "n")


def test_finanzas(notion):
    serve(
        notion,
        "Finanzas",
        [
            page(pid(1), Concepto=title("Web Sol"), Monto=number(150000.5), Tipo=select("Ingreso"),
                 Categoria=rich("Clientes"), Fecha=date_prop("2026-10-01")),
            page(pid(2), Concepto=title("Hosting"), Monto=number(12), Tipo=select("Gasto"),
                 Fecha=date_prop(None), _created="2026-09-20T03:00:00.000Z"),
            page(pid(3), Concepto=title("Sin tipo"), Monto=number(1), Tipo=select(None), Fecha=date_prop("2026-10-01")),
            page(pid(4), Concepto=title("Sin monto"), Monto=number(None), Tipo=select("Gasto")),
        ],
    )
    out = run("--solo", "Finanzas")
    web, hosting = Movimiento.objects.order_by("notion_page_id")
    assert (web.tipo, web.monto, web.moneda, web.categoria, web.fecha) == (
        "ingreso", Decimal("150000.50"), "ARS", "Clientes", date(2026, 10, 1),
    )
    assert (hosting.tipo, hosting.fecha) == ("gasto", date(2026, 9, 20))  # sin fecha: la de creación
    assert "Finanzas: 4 leídas, 2 creadas, 0 ya existían, 2 omitidas" in out


def test_contenido(notion):
    serve(
        notion,
        "Contenido",
        [
            page(pid(1), Idea=title("Reel demo"), Estado=status("Programado"), Pilar=select("Demostración"),
                 Formato=select("Reel"), Semana=select("S2"), Objetivo=select("Confianza"), Rubro=select("Gastronomía"),
                 Fecha=date_prop("2026-10-20"), Texto=rich("Texto"), CTA=rich("Escribinos"),
                 **{"Es demo": checkbox(True)}, Link=url_prop("https://instagram.com/p/x"), Resultado=rich("100 vistas")),
            page(pid(2), Idea=title("Banco"), Estado=status("Idea"), Pilar=select("Persona y proceso"),
                 Semana=select("Banco"), Formato=select("Carrusel")),
            page(pid(3), Idea=title("Oferta"), Pilar=select("Confianza y oferta"), Semana=select("Lanzamiento"),
                 Formato=select("Historia"), Objetivo=select("Negocio")),
            page(pid(4), Idea=title("Raro"), Pilar=select("Otro"), Formato=select("Podcast")),
        ],
    )
    run("--solo", "Contenido")
    demo, banco, oferta, raro = PiezaContenido.objects.order_by("notion_page_id")
    assert (demo.estado, demo.pilar, demo.formato, demo.semana, demo.objetivo) == (
        "programado", "demostracion", "reel", "s2", "confianza",
    )
    assert (demo.rubro, demo.fecha, demo.texto, demo.cta, demo.es_demo, demo.link, demo.resultado) == (
        "Gastronomía", date(2026, 10, 20), "Texto", "Escribinos", True, "https://instagram.com/p/x", "100 vistas",
    )
    assert (banco.estado, banco.pilar, banco.semana, banco.formato) == ("idea", "persona", "banco", "carrusel")
    assert (oferta.pilar, oferta.semana, oferta.formato, oferta.objetivo) == (
        "confianza", "lanzamiento", "historia", "negocio",
    )
    assert (raro.pilar, raro.formato, raro.estado) == ("", "", "idea")


# --- planes y contenido de la página --------------------------------------------------


def block(kind, text="", has_children=False, **extra):
    return {
        "object": "block",
        "id": f"blk-{kind}-{text}"[:30],
        "type": kind,
        "has_children": has_children,
        kind: {"rich_text": [{"plain_text": text, "annotations": {}}] if text else [], **extra},
    }


def serve_blocks(mock, block_id, blocks, has_more=False, cursor=None, match_cursor=None):
    params = {"start_cursor": match_cursor} if match_cursor else {}
    route = mock.get(f"{API}/blocks/{block_id}/children", params=params)
    route.mock(
        return_value=httpx.Response(200, json={"results": blocks, "has_more": has_more, "next_cursor": cursor})
    )


def test_planes_con_contenido_markdown_y_consulta(notion):
    consulta = Consulta.objects.create(nombre="Ana", negocio="Sol", contacto="1")
    serve(
        notion,
        "Planes",
        [
            page(pid(1), Plan=title("Plan — Sol — web"), Estado=select("revisado"), Nombre=rich("Ana"),
                 Negocio=rich("Sol"), Contacto=rich("+54 9 11"), Necesidad=select("web"),
                 Instagram=url_prop("https://instagram.com/sol"), _created="2026-10-02T12:00:00.000Z"),
            page(pid(2), Plan=title("Sin estado")),
        ],
    )
    serve_blocks(
        notion,
        pid(1),
        [
            block("heading_2", "Resumen"),
            block("paragraph", "Texto del plan"),
            block("bulleted_list_item", "Paso uno", has_children=True) | {"id": "child-1"},
            block("to_do", "Hecho", checked=True),
            block("code", "print(1)", language="python"),
        ],
    )
    serve_blocks(notion, "child-1", [block("bulleted_list_item", "Sub paso")])
    serve_blocks(notion, pid(2), [])
    out = run("--solo", "Planes")
    uno, dos = PlanTrabajo.objects.order_by("notion_page_id")
    assert uno.titulo == "Plan — Sol — web" and uno.estado == "revisado" and uno.consulta == consulta
    assert uno.markdown == (
        "## Resumen\n\nTexto del plan\n\n- Paso uno\n  - Sub paso\n\n- [x] Hecho\n\n```python\nprint(1)\n```"
    )
    assert uno.propiedades == {
        "Nombre": "Ana", "Negocio": "Sol", "Contacto": "+54 9 11", "Necesidad": "web",
        "Instagram": "https://instagram.com/sol", "Estado": "revisado",
    }
    assert uno.creado == datetime(2026, 10, 2, 12, 0, tzinfo=ZoneInfo("UTC"))
    assert (dos.estado, dos.markdown, dos.consulta) == ("nuevo", "", None)
    assert "Planes: 2 leídas, 2 creadas" in out


def test_planes_sigue_la_paginacion_de_bloques(notion):
    serve(notion, "Planes", [page(pid(1), Plan=title("P"))])
    serve_blocks(notion, pid(1), [block("paragraph", "Dos")], match_cursor="c2")  # primero: el más específico
    serve_blocks(notion, pid(1), [block("paragraph", "Uno")], has_more=True, cursor="c2")
    run("--solo", "Planes")
    assert PlanTrabajo.objects.get().markdown == "Uno\n\nDos"


def test_blocks_to_markdown_anotaciones_y_tipos():
    text = [
        {"plain_text": "hola ", "annotations": {"bold": True}},
        {"plain_text": "x", "annotations": {"code": True}},
        {"plain_text": " link", "annotations": {}, "href": "https://a.com"},
    ]
    blocks = [
        {"type": "paragraph", "has_children": False, "paragraph": {"rich_text": text}},
        {"type": "numbered_list_item", "has_children": False, "numbered_list_item": {"rich_text": text[:1]}},
        {"type": "quote", "has_children": False, "quote": {"rich_text": text[:1]}},
        {"type": "divider", "has_children": False, "divider": {}},
        {"type": "heading_1", "has_children": False, "heading_1": {"rich_text": text[:1]}},
        {"type": "child_page", "has_children": True, "child_page": {"title": "x"}},
    ]
    md = importer.blocks_to_markdown(blocks, children=lambda b: [])
    assert md == "**hola** `x` [link](https://a.com)\n\n1. **hola**\n\n> **hola**\n\n---\n\n# **hola**"


# --- idempotencia, dry-run, flags -----------------------------------------------------


def test_es_idempotente_y_no_pisa_lo_editado_en_el_panel(notion):
    serve(notion, "Ideas", [page(pid(1), Idea=title("Sorteo")), page(pid(2), Idea=title("Otra"))])
    assert "2 creadas, 0 ya existían" in run("--solo", "Ideas")
    Idea.objects.filter(notion_page_id=raw(1)).update(titulo="Editada en el panel")
    out = run("--solo", "Ideas")
    assert "2 leídas, 0 creadas, 2 ya existían, 0 omitidas" in out
    assert Idea.objects.count() == 2
    assert Idea.objects.get(notion_page_id=raw(1)).titulo == "Editada en el panel"


def test_dry_run_no_escribe_pero_cuenta(notion):
    serve(notion, "Ideas", [page(pid(1), Idea=title("Sorteo"))])
    serve(notion, "Planes", [page(pid(2), Plan=title("P"))])
    out = run("--solo", "Ideas", "--dry-run")
    assert "Ideas: 1 leídas, 1 creadas" in out and "dry-run" in out
    assert not Idea.objects.exists()
    run("--solo", "Planes", "--dry-run")  # no lee los bloques (no hay ruta mockeada)
    assert not PlanTrabajo.objects.exists()


def test_textos_largos_se_recortan_al_largo_de_la_columna(notion):
    # En Postgres un texto más largo que la columna tira toda la base (está en una transacción).
    serve(notion, "Trabajo", [page(pid(1), Tarea=title("T" * 500), Lugar=select("L" * 300), Estado=status("Done"))])
    out = run("--solo", "Trabajo")
    t = Tarea.objects.get()
    assert len(t.titulo) == 300 and len(t.lugar) == 120
    assert "Trabajo: 1 leídas, 1 creadas" in out and "recortado" in out


def test_una_fila_invalida_se_omite_con_aviso_en_dry_run_y_al_importar(notion):
    # monto con más dígitos que la columna (max_digits=12): Postgres lo rechazaría
    paginas = [
        page(pid(1), Concepto=title("Bien"), Monto=number(10), Tipo=select("Gasto"), Fecha=date_prop("2026-10-01")),
        page(pid(2), Concepto=title("Rota"), Monto=number(10**13), Tipo=select("Gasto"), Fecha=date_prop("2026-10-01")),
    ]
    serve(notion, "Finanzas", paginas)
    out = run("--solo", "Finanzas", "--dry-run")
    assert "Finanzas: 2 leídas, 1 creadas, 0 ya existían, 1 omitidas" in out
    assert "Rota" in out and "monto" in out
    assert not Movimiento.objects.exists()
    out = run("--solo", "Finanzas")
    assert [mv.concepto for mv in Movimiento.objects.all()] == ["Bien"]


def test_dry_run_cuenta_lo_que_ya_existe(notion):
    serve(notion, "Ideas", [page(pid(1), Idea=title("Sorteo"))])
    run("--solo", "Ideas")
    assert "1 ya existían" in run("--solo", "Ideas", "--dry-run")


def test_solo_acepta_nombre_sin_mayusculas_ni_tildes_y_primera_palabra(notion):
    serve(notion, "Compromisos y agenda", [])
    serve(notion, "Contactos", [])
    assert "Compromisos y agenda:" in run("--solo", "compromisos")
    assert "Contactos:" in run("--solo", "CONTACTOS")


def test_solo_desconocido(notion):
    with pytest.raises(CommandError, match="Trabajo"):
        run("--solo", "Academico")


def test_sin_solo_importa_todas_las_bases(notion):
    for base in DBS:
        serve(notion, base, [])
    out = run()
    for base in DBS:
        assert f"{base}: 0 leídas" in out


def test_sin_token(settings, notion):
    settings.NOTION_TOKEN = ""
    with pytest.raises(CommandError, match="NOTION_TOKEN"):
        run()


def test_base_sin_id_se_saltea(settings, notion):
    settings.NOTION_IMPORT_DBS = {"Ideas": ""}
    assert "Ideas: sin id" in run("--solo", "Ideas")


def test_si_una_base_falla_importa_las_demas_y_termina_con_error(notion):
    notion.post(f"{API}/databases/{DBS['Trabajo']}/query").mock(
        return_value=httpx.Response(404, json={"object": "error", "code": "object_not_found", "message": "nope"})
    )
    serve(notion, "Ideas", [page(pid(1), Idea=title("Sorteo"))])
    out = StringIO()
    with pytest.raises(CommandError, match="Trabajo"):
        call_command("importar_notion", "--solo", "Trabajo", "--solo", "Ideas", stdout=out)
    assert Idea.objects.count() == 1
    assert "Trabajo: ERROR" in out.getvalue()


def test_solo_lee_de_notion(notion):
    for base in DBS:
        serve(notion, base, [page(pid(1), Idea=title("x"), Plan=title("x"), Tarea=title("x"))])
    notion.get(url__regex=rf"{API}/blocks/.*/children").mock(
        return_value=httpx.Response(200, json={"results": [], "has_more": False, "next_cursor": None})
    )
    run()
    for call in notion.calls:
        req = call.request
        assert (req.method, req.url.path.endswith("/query")) in {("POST", True), ("GET", False)}
        assert req.url.path.startswith("/v1/databases/") or req.url.path.startswith("/v1/blocks/")
