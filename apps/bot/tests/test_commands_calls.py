"""/llamadas (2.T2) con FakeCallLog cargado desde un payload grabado (formato de
`call_to_dict`, el mismo dict que recibe `notify_call_summary`)."""

import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from freezegun import freeze_time

from apps.bot.calls_text import format_call_line, format_pending_callbacks, mmss, month_minutes
from apps.bot.router import router
from apps.bot.testing import FakeOwnerBot, command_update
from apps.bot.voice_alerts import call_from_dict
from core import costs
from core.contracts import registry
from core.contracts.fakes import FakeCallLog
from core.contracts.types import Call

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 9, 26, 12, 0, tzinfo=timezone.utc)  # sábado 09:00 en Córdoba

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("tg_settings")]


def recorded_calls() -> list[Call]:
    return [call_from_dict(d) for d in json.loads((FIXTURES / "calls_recent.json").read_text())]


@pytest.fixture
def call_log():
    log = FakeCallLog()
    with registry.override("call_log", log):
        yield log


@pytest.fixture
def loaded(call_log):
    for call in recorded_calls():
        call_log.record(call)
    return call_log


@pytest.fixture
def bot():
    return FakeOwnerBot()


def run(bot):
    with freeze_time(NOW):
        assert router.dispatch(command_update("/llamadas"), bot=bot)
    return bot.sent[-1]


def test_registrado_con_descripcion():
    assert router.commands["llamadas"].description == "Últimas llamadas del asistente de voz"


def test_doce_llamadas_muestra_diez(loaded, bot):
    with freeze_time(NOW):
        costs.track("vapi", "llamada", "1.234")
        costs.track("anthropic:haiku", "score", "0.50")  # no cuenta como voz
    msg = run(bot)
    text = msg["text"]
    ultimas = text.split("📞 *Últimas llamadas*", 1)[1]
    assert ultimas.count("\n• ") == 10
    # la más nueva primero; las de agosto (1 y 2) no entran en las 10
    assert ultimas.index("Tomás") < ultimas.index("Elena") < ultimas.index("Raúl")
    assert "Ana" not in text
    assert "Carlos" in text.split("📞 *Últimas llamadas*")[0]  # pendiente de agosto, arriba
    # fecha/hora Córdoba, mm:ss, USD con coma, resultado legible
    assert "• 24/09 12:44 · Tomás · 11:15 · USD 0,93 · ❔ Sin datos" in ultimas
    assert "• 22/09 10:36 · Raúl · 9:15 · USD 0,79 · 🔁 Pidió que lo llamen ⚠️" in ultimas
    assert "• 19/09 15:24 · sin nombre · 0:12 · USD 0,58 · 👋 Cortó" in ultimas
    assert "🔴 Derivada en vivo" in ultimas
    # total de voz del mes (solo vapi) + minutos de septiembre
    assert "🎙 *Voz este mes:* USD 1,23 · 50 min" in text
    assert "⛔" not in text
    # botones ficha:<lead_id> solo para las llamadas con lead
    data = [row[0].callback_data for row in msg["buttons"]]
    assert data == ["ficha:14", "ficha:13", "ficha:11", "ficha:10", "ficha:8", "ficha:7", "ficha:5"]
    assert msg["buttons"][0][0].text == "📋 Tomás"


def test_vacio(call_log, bot):
    msg = run(bot)
    assert msg["text"].startswith("📞 Todavía no hubo llamadas")
    assert "Voz este mes:* USD 0,00 · 0 min" in msg["text"]
    assert msg["buttons"] is None


def test_para_devolver_arriba(loaded, bot):
    text = run(bot)["text"]
    assert text.startswith("📌 *Para devolver* (3)")
    pendientes = text.split("📞 *Últimas llamadas*")[0]
    # la más vieja primero, con teléfono y resumen
    assert pendientes.index("Carlos") < pendientes.index("Lucía") < pendientes.index("Raúl")
    assert "• Carlos · +54 9 3492 55-1001 · desde 31/08 10:04" in pendientes
    assert "Lucía preguntó por una web" in pendientes


def test_sin_pendientes_no_hay_seccion(call_log, bot):
    call_log.record(Call(0, "v1", 90, Decimal("0.2"), "derivado_ahora", nombre="Ana", created_at=NOW))
    text = run(bot)["text"]
    assert "Para devolver" not in text
    assert text.startswith("📞 *Últimas llamadas*")
    assert "• 26/09 09:00 · Ana · 1:30 · USD 0,20 · 🔴 Derivada en vivo" in text


def test_corte_de_presupuesto(loaded, bot):
    with freeze_time(NOW):
        costs.track("vapi", "llamada", "3.00")
        costs.track("anthropic:sonnet", "fabrica", "5.60")  # 8.60 + 0.60 >= 9
    text = run(bot)["text"]
    assert "USD 3,00" in text
    assert "⛔ Voz cortada por presupuesto" in text


def test_recorte_a_4096(call_log, bot):
    for i in range(10):
        call_log.record(Call(0, f"largo{i}", 60, Decimal("0.1"), "callback_agendado", resumen="x" * 500,
                             nombre=f"N{i}" + "ñ" * 400, telefono="+54 9 3492 555555",
                             callback_pendiente=True, lead_id=i + 1,
                             created_at=datetime(2026, 9, 1 + i, tzinfo=timezone.utc)))
    msg = run(bot)
    text = msg["text"]
    assert len(text) <= 4096
    assert "más" in text  # "… y N más"
    assert text.rstrip().endswith("min")  # el pie de voz siempre queda
    assert "Voz este mes" in text
    assert all(len(row[0].text) <= 60 for row in msg["buttons"])


def test_nombre_con_markdown_se_escapa(call_log, bot):
    call_log.record(Call(0, "md", 5, Decimal("0"), "abandono", nombre="Pan_y*Vino", created_at=NOW))
    assert "Pan\\_y\\*Vino" in run(bot)["text"]


def test_error_del_call_log(bot):
    class Roto:
        def recent(self, n=10):
            raise RuntimeError("db caída")

    with registry.override("call_log", Roto()):
        msg = run(bot)
    assert msg["text"].startswith("⚠️ No pude leer las llamadas")


# --- funciones puras (reutilizables por 4.T1) ----------------------------------------


def test_format_pending_callbacks_vacio():
    assert format_pending_callbacks([]) == ""


def test_format_pending_callbacks_limite():
    calls = [Call(i, f"v{i}", 1, Decimal("0"), "callback_agendado", nombre="Z" * 50, resumen="r" * 200,
                  callback_pendiente=True, created_at=NOW) for i in range(100)]
    out = format_pending_callbacks(calls, limit=500)
    assert len(out) <= 500
    assert out.startswith("📌 *Para devolver* (100)")
    assert "más" in out


def test_helpers():
    assert mmss(0) == "0:00"
    assert mmss(605) == "10:05"
    call = Call(1, "v", 61, Decimal("0.005"), "raro", created_at=NOW)
    assert format_call_line(call) == "• 26/09 09:00 · sin nombre · 1:01 · USD 0,01 · raro"
    start, end = datetime(2026, 9, 1, tzinfo=timezone.utc), datetime(2026, 10, 1, tzinfo=timezone.utc)
    assert month_minutes([call, Call(2, "w", 60, Decimal("0"), created_at=None)], start, end) == 2
