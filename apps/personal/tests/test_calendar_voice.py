"""Criterio de aceptación de 4.P2: los tests del webhook de voz (2.V2) de
`check_availability` y `schedule_callback` pasan con `GoogleCalendar` y Google mockeado.

Se importan los mismos casos de `apps.voice.tests.test_webhook` (sin tocar
`apps/voice`) y se reemplaza solo el fixture `ports`: el calendario es
`GoogleCalendar` real hablando por HTTP con `GoogleSim` (respx, con estado), y el
puerto se resuelve por `JARVIS_PORTS["calendar"]` como en producción.
"""

import pytest

from apps.personal.calendar import GoogleCalendar
from core.contracts import registry
from core.contracts.fakes import FakeLeadRepository, FakeNotifier

from apps.voice.tests.test_webhook import (  # noqa: F401  (fixtures y casos reusados)
    frozen,
    secret,
    test_check_availability,
    test_check_availability_saltea_eventos_y_lo_que_ya_paso,
    test_check_availability_sin_horarios,
    test_schedule_callback_con_argumentos_string,
    test_schedule_callback_fecha_invalida,
    test_schedule_callback_horario_ocupado,
    test_schedule_callback_no_disponible_ofrece_alternativas,
    test_schedule_callback_reusa_lead_por_telefono,
    test_schedule_callback_sin_zona_asume_cordoba,
    test_solo_tool_with_tool_call_list,
    test_tools_con_presupuesto_cortado_no_ejecutan,
)

from .google_sim import GoogleSim, configure, save_credential

pytestmark = [pytest.mark.django_db, pytest.mark.urls("apps.voice.tests.urls")]


class RecordingGoogleCalendar(GoogleCalendar):
    """`GoogleCalendar` real + `events` con la forma de `FakeCalendar.events`
    (lo que asertan los tests de voz), leídos de lo que recibió el Google simulado."""

    def __init__(self, sim: GoogleSim) -> None:
        super().__init__()
        self.sim = sim

    @property
    def events(self):
        return self.sim.event_tuples()


@pytest.fixture
def ports(settings):
    configure(settings)
    save_credential(expired=True)  # de paso, el primer uso renueva el access token
    with GoogleSim() as sim:
        settings.JARVIS_PORTS = {"calendar": "apps.personal.tests.test_calendar_voice.make_calendar"}
        _current["sim"] = sim
        registry.reset()
        cal = registry.get_calendar()
        assert isinstance(cal, RecordingGoogleCalendar)
        notifier, repo = FakeNotifier(), FakeLeadRepository()
        with registry.override("notifier", notifier), registry.override("lead_repository", repo):
            yield cal, notifier, repo
        _current.clear()
        registry.reset()


_current: dict = {}


def make_calendar() -> RecordingGoogleCalendar:
    """Factory para `JARVIS_PORTS` (el registro llama sin argumentos)."""
    return RecordingGoogleCalendar(_current["sim"])


def test_la_voz_uso_google_de_verdad(client, secret, ports):  # noqa: F811
    """Además de los casos reusados: el webhook pasó por HTTP (freeBusy + insert)."""
    from apps.voice.tests.test_webhook import load, only_result, post

    cal, _, _ = ports
    result = only_result(post(client, load("tool_calls_schedule_callback")), "call_Sch3dul3")
    assert result.startswith("Agendado")
    assert cal.sim.token.call_count == 1
    assert cal.sim.freebusy.call_count >= 1
    assert cal.sim.events.call_count == 1
    assert cal.events[0][0] == "gcal-event-1"
