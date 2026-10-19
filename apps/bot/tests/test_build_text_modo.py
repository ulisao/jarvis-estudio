"""8.T1: el mensaje de /armar landing dice si salió a medida o con plantilla."""

import pytest

from apps.bot import build_text
from core.contracts.types import Deliverable, ServiceKind


def _d(**kw):
    base = dict(id=7, lead_id=3, kind=ServiceKind.LANDING, preview_url="https://p.invalid/x")
    base.update(kw)
    return Deliverable(**base)


def test_modo_html_lista_datos_que_faltan():
    d = _d(content={"modo": "html", "bytes": 100, "fotos": []}, campos_completar=["whatsapp", "direccion", "horarios"])
    t = build_text.result_text(d, "Ferretería")
    assert "Landing a medida" in t
    assert "Datos que faltan para completarla: WhatsApp, dirección, horarios" in t
    assert "COMPLETAR" not in t
    assert "plantilla" not in t


def test_modo_html_sin_faltantes_no_muestra_linea():
    d = _d(content={"modo": "html"}, campos_completar=[])
    t = build_text.result_text(d, "X")
    assert "Landing a medida" in t
    assert "Datos que faltan" not in t and "COMPLETAR" not in t


def test_respaldo_con_nota_recorta_motivo():
    nota = "El HTML no pasó la validación: " + "x" * 400 + "\nsegunda línea"
    d = _d(content={"hero": {}}, campos_completar=["nombre"], nota=nota)
    t = build_text.result_text(d, "X")
    assert "Se armó con la plantilla (la versión a medida falló: El HTML no pasó" in t
    assert "segunda línea" not in t
    assert "x" * 250 not in t
    assert "\\[COMPLETAR]" in t and "• nombre" in t
    assert "Landing a medida" not in t


def test_plantilla_sin_nota_como_antes():
    d = _d(content={"hero": {}}, campos_completar=["nombre"])
    t = build_text.result_text(d, "X")
    assert "plantilla" not in t and "a medida" not in t
    assert "\\[COMPLETAR]" in t and "• nombre" in t


def test_nota_ignorada_en_otros_servicios():
    d = _d(kind=ServiceKind.BOT_WHATSAPP, nota="algo")
    assert "plantilla" not in build_text.result_text(d, "X")


@pytest.mark.django_db
def test_to_contract_pasa_nota():
    from apps.factory.models import Deliverable as Row

    row = Row.objects.create(lead_id=1, kind="landing", nota="motivo")
    assert row.to_contract().nota == "motivo"
    assert Row.objects.create(lead_id=2, kind="landing").to_contract().nota == ""
