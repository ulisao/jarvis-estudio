"""9.P1 — `NotionWorkPlanWriter`: Markdown -> bloques de Notion y creación de la página en "Planes".

HTTP simulado con respx (cero llamadas reales). El schema de la base "Planes" está armado
a mano con el formato de la API 2022-06-28.
"""

import json
import re

import httpx
import pytest
import respx

from apps.personal.models import NotionSource
from apps.personal.notion_plan import (
    NotionWorkPlanWriter,
    PlanNotionClient,
    map_language,
    markdown_to_blocks,
)
from apps.personal.notion_write import (
    RICH_TEXT_MAX,
    CreateOnlyNotionClient,
    ForbiddenNotionCall,
    NotionNotConfigured,
    NotionWriteError,
)
from core.contracts import WorkPlanWriter

pytestmark = pytest.mark.django_db

API = "https://api.notion.com/v1"
DB_PLANES = "4e5f60718293a4b5c6d7e8f90a1b2c3d"
PAGE_ID = "5f60718293a4b5c6d7e8f90a1b2c3d4e"
PAGE_ID_DASHED = "5f607182-93a4-b5c6-d7e8-f90a1b2c3d4e"
PAGE_URL = "https://www.notion.so/Plan-5f60718293a4b5c6d7e8f90a1b2c3d4e"

SCHEMA = {
    "object": "database",
    "id": DB_PLANES,
    "properties": {
        "Nombre": {"id": "title", "type": "title", "title": {}},
        "Estado": {"id": "a", "type": "select", "select": {"options": []}},
        "Negocio": {"id": "b", "type": "rich_text", "rich_text": {}},
        "Email": {"id": "c", "type": "email", "email": {}},
        "Teléfono": {"id": "d", "type": "phone_number", "phone_number": {}},
        "Web": {"id": "e", "type": "url", "url": {}},
        "Presupuesto": {"id": "f", "type": "number", "number": {}},
        "Creado": {"id": "g", "type": "created_time", "created_time": {}},
    },
}


@pytest.fixture
def token(settings):
    settings.NOTION_TOKEN = "secret_test_token"


@pytest.fixture
def planes():
    return NotionSource.objects.create(nombre="Planes", database_id=DB_PLANES, activo=False, escribible=False)


class Sim:
    def __init__(self, mock):
        self.mock = mock
        self.get = mock.get(f"{API}/databases/{DB_PLANES}").mock(return_value=httpx.Response(200, json=SCHEMA))
        self.post = mock.post(f"{API}/pages").mock(
            return_value=httpx.Response(200, json={"id": PAGE_ID_DASHED, "url": PAGE_URL})
        )
        self.patch = mock.patch(url__regex=rf"^{API}/blocks/[0-9a-f-]+/children$").mock(
            return_value=httpx.Response(200, json={"results": []})
        )

    def create_body(self):
        return json.loads(self.post.calls.last.request.content)

    def patch_bodies(self):
        return [json.loads(c.request.content) for c in self.patch.calls]


@pytest.fixture
def sim():
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as mock:
        yield Sim(mock)


# --- markdown -> bloques ------------------------------------------------------------------


def text_of(block):
    return "".join(p["text"]["content"] for p in block[block["type"]]["rich_text"])


def test_encabezados_y_parrafos():
    blocks = markdown_to_blocks("# Uno\n## Dos\n### Tres\n#### Cuatro\n\nHola\nmundo\n\n\nOtro")
    assert [b["type"] for b in blocks] == [
        "heading_1", "heading_2", "heading_3", "heading_3", "paragraph", "paragraph"
    ]
    assert [text_of(b) for b in blocks] == ["Uno", "Dos", "Tres", "Cuatro", "Hola\nmundo", "Otro"]
    assert all(b["object"] == "block" for b in blocks)


def test_listas_y_tareas():
    blocks = markdown_to_blocks("- a\n* b\n1. c\n2) d\n- [ ] e\n- [x] f\n- [X] g")
    assert [b["type"] for b in blocks] == [
        "bulleted_list_item", "bulleted_list_item", "numbered_list_item", "numbered_list_item",
        "to_do", "to_do", "to_do",
    ]
    assert [text_of(b) for b in blocks] == list("abcdefg")
    assert [b["to_do"]["checked"] for b in blocks[4:]] == [False, True, True]


def test_bloque_de_codigo_con_lenguaje():
    md = "Antes\n```py\nprint('# no es heading')\n\n- ni lista\n```\nDespués"
    blocks = markdown_to_blocks(md)
    assert [b["type"] for b in blocks] == ["paragraph", "code", "paragraph"]
    assert blocks[1]["code"]["language"] == "python"
    assert text_of(blocks[1]) == "print('# no es heading')\n\n- ni lista"


def test_bloque_de_codigo_sin_cerrar_llega_hasta_el_final():
    blocks = markdown_to_blocks("```\nx = 1")
    assert blocks[0]["code"]["language"] == "plain text"
    assert text_of(blocks[0]) == "x = 1"


@pytest.mark.parametrize("fence, expected", [
    ("", "plain text"), ("js", "javascript"), ("JavaScript", "javascript"), ("sh", "shell"),
    ("yml", "yaml"), ("python", "python"), ("klingon", "plain text"), ("ts", "typescript"),
])
def test_mapeo_de_lenguajes(fence, expected):
    assert map_language(fence) == expected


def test_negrita_e_inline_code_son_anotaciones():
    (block,) = markdown_to_blocks("Hola **fuerte** y `code` fin")
    parts = block["paragraph"]["rich_text"]
    assert [p["text"]["content"] for p in parts] == ["Hola ", "fuerte", " y ", "code", " fin"]
    assert [bool(p.get("annotations", {}).get("bold")) for p in parts] == [False, True, False, False, False]
    assert [bool(p.get("annotations", {}).get("code")) for p in parts] == [False, False, False, True, False]


def test_markup_sin_cerrar_queda_literal():
    (block,) = markdown_to_blocks("2 ** 3 y `abierto")
    assert text_of(block) == "2 ** 3 y `abierto"


def test_negrita_dentro_de_lista_y_heading():
    blocks = markdown_to_blocks("## **Ojo** acá\n- **x** y")
    assert blocks[0]["heading_2"]["rich_text"][0]["annotations"]["bold"] is True
    assert blocks[1]["bulleted_list_item"]["rich_text"][0]["annotations"]["bold"] is True


def test_rich_text_se_parte_en_2000():
    blocks = markdown_to_blocks("a" * 4500 + "\n\n```\n" + "b" * 2001 + "\n```")
    for b in blocks:
        assert all(len(p["text"]["content"]) <= RICH_TEXT_MAX for p in b[b["type"]]["rich_text"])
    assert [len(p["text"]["content"]) for p in blocks[0]["paragraph"]["rich_text"]] == [2000, 2000, 500]
    assert [len(p["text"]["content"]) for p in blocks[1]["code"]["rich_text"]] == [2000, 1]


def test_un_bloque_no_pasa_de_100_objetos_de_texto():
    # Notion rechaza (400) más de 100 objetos de texto por bloque y el plan ya está pagado.
    (parrafo,) = markdown_to_blocks(" ".join(f"**b{i}**" for i in range(150)))
    (codigo,) = markdown_to_blocks("```\n" + "c" * (RICH_TEXT_MAX * 120) + "\n```")
    for block in (parrafo, codigo):
        parts = block[block["type"]]["rich_text"]
        assert len(parts) == 100
        assert all(len(p["text"]["content"]) <= RICH_TEXT_MAX for p in parts)
        assert parts[-1]["text"]["content"].endswith("…")


def test_markdown_vacio_no_da_bloques():
    assert markdown_to_blocks("") == []
    assert markdown_to_blocks("\n\n  \n") == []


# --- publish ------------------------------------------------------------------------------


def test_cumple_el_contrato():
    assert isinstance(NotionWorkPlanWriter(), WorkPlanWriter)


def test_publica_y_devuelve_la_url(token, planes, sim):
    url = NotionWorkPlanWriter().publish("Plan — Ferretería", "# Hola\n\n- [ ] algo")
    assert url == PAGE_URL
    body = sim.create_body()
    assert body["parent"] == {"database_id": DB_PLANES}
    assert body["properties"]["Nombre"]["title"][0]["text"]["content"] == "Plan — Ferretería"
    assert [b["type"] for b in body["children"]] == ["heading_1", "to_do"]
    assert sim.patch.call_count == 0
    assert sim.post.calls.last.request.headers["Authorization"] == "Bearer secret_test_token"


def test_mas_de_100_bloques_se_parten_en_tandas(token, planes, sim):
    NotionWorkPlanWriter().publish("Plan", "\n".join(f"- item {i}" for i in range(250)))
    assert len(sim.create_body()["children"]) == 100
    bodies = sim.patch_bodies()
    assert [len(b["children"]) for b in bodies] == [100, 50]
    assert text_of(bodies[0]["children"][0]) == "item 100"
    assert text_of(bodies[1]["children"][-1]) == "item 249"
    assert sim.patch.calls[0].request.url.path == f"/v1/blocks/{PAGE_ID_DASHED}/children"
    assert sim.patch.calls[0].request.method == "PATCH"


def test_exactamente_100_bloques_no_hace_patch(token, planes, sim):
    NotionWorkPlanWriter().publish("Plan", "\n".join(f"- {i}" for i in range(100)))
    assert sim.patch.call_count == 0


def test_falla_al_agregar_hijos_avisa_con_la_url(token, planes, sim):
    sim.patch.mock(return_value=httpx.Response(500, json={"message": "boom"}))
    with pytest.raises(NotionWriteError, match="boom") as exc:
        NotionWorkPlanWriter().publish("Plan", "\n".join(f"- {i}" for i in range(150)))
    assert PAGE_URL in str(exc.value)


def test_propiedades_solo_las_que_existen_y_con_su_tipo(token, planes, sim):
    NotionWorkPlanWriter().publish(
        "Plan",
        "x",
        propiedades={
            "Estado": "nuevo",
            "negocio": "Ferretería",  # sin distinguir mayúsculas
            "Email": "a@b.com",
            "Teléfono": "+54 351 1234",
            "Web": "https://x.com",
            "Presupuesto": 5,  # tipo no soportado
            "Creado": "hoy",  # tipo no soportado
            "Inexistente": "x",
            "Nombre": "pisa el título?",  # el título sale de `titulo`
            "Vacío": "",
        },
    )
    props = sim.create_body()["properties"]
    assert props["Estado"] == {"select": {"name": "nuevo"}}
    assert props["Negocio"]["rich_text"][0]["text"]["content"] == "Ferretería"
    assert props["Email"] == {"email": "a@b.com"}
    assert props["Teléfono"] == {"phone_number": "+54 351 1234"}
    assert props["Web"] == {"url": "https://x.com"}
    assert props["Nombre"]["title"][0]["text"]["content"] == "Plan"
    assert set(props) == {"Nombre", "Estado", "Negocio", "Email", "Teléfono", "Web"}


def test_propiedades_texto_largo_y_valores_none(token, planes, sim):
    NotionWorkPlanWriter().publish("Plan", "x", propiedades={"Negocio": "z" * 2500, "Estado": None})
    props = sim.create_body()["properties"]
    assert [len(p["text"]["content"]) for p in props["Negocio"]["rich_text"]] == [2000, 500]
    assert "Estado" not in props


def test_sin_fuente_planes_error_claro(token, sim):
    with pytest.raises(NotionNotConfigured, match="Planes"):
        NotionWorkPlanWriter().publish("Plan", "x")
    assert sim.post.call_count == 0


def test_fuente_planes_sin_id_error_claro(token, sim):
    NotionSource.objects.create(nombre="Planes", database_id="")
    with pytest.raises(NotionNotConfigured, match="admin"):
        NotionWorkPlanWriter().publish("Plan", "x")


def test_sin_token_error_claro(settings, planes, sim):
    settings.NOTION_TOKEN = ""
    with pytest.raises(NotionNotConfigured, match="NOTION_TOKEN"):
        NotionWorkPlanWriter().publish("Plan", "x")


def test_titulo_vacio_es_valueerror(token, planes, sim):
    with pytest.raises(ValueError):
        NotionWorkPlanWriter().publish("  ", "x")


def test_error_de_notion_se_propaga_como_notionwriteerror(token, planes, sim):
    sim.post.mock(return_value=httpx.Response(404, json={"message": "no compartida"}))
    with pytest.raises(NotionWriteError, match="no compartida"):
        NotionWorkPlanWriter().publish("Plan", "x")


def test_nombre_de_la_base_sin_distinguir_mayusculas(token, sim):
    NotionSource.objects.create(nombre="PLANES", database_id=DB_PLANES)
    assert NotionWorkPlanWriter().publish("Plan", "x") == PAGE_URL


# --- lista blanca -------------------------------------------------------------------------


@pytest.mark.parametrize("method, path", [
    ("PATCH", f"/v1/blocks/{PAGE_ID}/children"),  # página que este cliente no creó
    ("PATCH", f"/v1/pages/{PAGE_ID}"),
    ("DELETE", f"/v1/blocks/{PAGE_ID}"),
    ("GET", f"/v1/blocks/{PAGE_ID}/children"),
    ("PATCH", f"/v1/databases/{DB_PLANES}"),
    ("POST", f"/v1/databases/{DB_PLANES}/query"),
])
def test_cliente_rechaza_todo_antes_de_crear(method, path):
    with respx.mock(assert_all_mocked=True) as mock:
        client = PlanNotionClient("secret_test_token")
        with pytest.raises(ForbiddenNotionCall):
            client._send(method, path, {})
        assert mock.calls.call_count == 0


def test_solo_agrega_hijos_a_paginas_que_creo(sim):
    client = PlanNotionClient("secret_test_token")
    client.create_page({"parent": {"database_id": DB_PLANES}, "properties": {}})
    client.append_children(PAGE_ID_DASHED, [{"object": "block"}])  # con guiones
    client.append_children(PAGE_ID, [{"object": "block"}])  # sin guiones
    assert sim.patch.call_count == 2
    with pytest.raises(ForbiddenNotionCall):
        client.append_children("0000c0ffee0040008000000000000001", [])
    with pytest.raises(ForbiddenNotionCall):
        client._send("PATCH", f"/v1/pages/{PAGE_ID}", {})
    with pytest.raises(ForbiddenNotionCall):
        client._send("DELETE", f"/v1/blocks/{PAGE_ID}/children", {})
    assert sim.patch.call_count == 2


def test_el_cliente_de_4p3_sigue_sin_poder_agregar_hijos():
    assert not CreateOnlyNotionClient("t")._permitted("PATCH", f"/v1/blocks/{PAGE_ID}/children")


def test_publish_no_hace_otras_llamadas(token, planes, sim):
    NotionWorkPlanWriter().publish("Plan", "\n".join(f"- {i}" for i in range(120)))
    seen = {(c.request.method, re.sub(r"[0-9a-f-]{32,36}", "ID", c.request.url.path)) for c in sim.mock.calls}
    assert seen == {("GET", "/v1/databases/ID"), ("POST", "/v1/pages"), ("PATCH", "/v1/blocks/ID/children")}
