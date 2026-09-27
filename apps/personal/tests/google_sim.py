"""Google Calendar simulado con respx para los tests de 4.P2.

Parte de las respuestas grabadas de `fixtures/google/` (armadas a mano con el formato
real de OAuth y Calendar v3) y guarda estado: los eventos insertados aparecen como
bloques ocupados en los `freeBusy` siguientes.
"""

from __future__ import annotations

import copy
import itertools
import json
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from pathlib import Path

import httpx
import respx
from django.utils import timezone

from apps.personal import calendar as gcal
from apps.personal.models import GoogleCredential

FIX = Path(__file__).parent / "fixtures" / "google"
FREEBUSY = f"{gcal.API}/freeBusy"
EVENTS = f"{gcal.API}/calendars/primary/events"
REFRESH = "1//0gTEST-refresh-token"
ACCESS = "ya29.a0AfB_test-access-0"


def load(name: str) -> dict:
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


def configure(settings) -> None:
    settings.GOOGLE_OAUTH_CLIENT_ID = "123456789012-test.apps.googleusercontent.com"
    settings.GOOGLE_OAUTH_CLIENT_SECRET = "GOCSPX-test-secret"
    settings.GOOGLE_CALENDAR_ID = "primary"
    settings.CALENDAR_SLOTS = "1-5 18:00-21:00"
    settings.GOOGLE_TOKEN_KEY = ""


def save_credential(expired: bool = False) -> GoogleCredential:
    delta = timedelta(minutes=-5) if expired else timedelta(minutes=50)
    return GoogleCredential.objects.create(
        pk=1,
        refresh_token_enc=gcal.encrypt(REFRESH),
        access_token_enc=gcal.encrypt(ACCESS),
        expires_at=timezone.now() + delta,
        scopes=" ".join(gcal.SCOPES),
    )


def _dt(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _z(dt: datetime) -> str:
    """Como lo devuelve freeBusy: UTC con `Z`."""
    return dt.astimezone(dt_timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class GoogleSim:
    """Router respx con freeBusy/events.insert/token con estado."""

    def __init__(self, busy: list[tuple[datetime, datetime]] | None = None) -> None:
        self.busy = list(busy or [])
        self.inserted: list[dict] = []
        self._ids = itertools.count(1)
        self.router = respx.mock(assert_all_called=False, assert_all_mocked=True)
        self.token = self.router.post(gcal.TOKEN_URL).mock(return_value=httpx.Response(200, json=load("token_refresh")))
        self.freebusy = self.router.post(FREEBUSY).mock(side_effect=self._freebusy)
        self.events = self.router.post(EVENTS).mock(side_effect=self._insert)

    def __enter__(self) -> "GoogleSim":
        self.router.__enter__()
        return self

    def __exit__(self, exc_type, *exc) -> None:
        # Sin reset: las llamadas quedan para asertar después del `with`.
        self.router.stop(clear=False, reset=False, quiet=exc_type is not None)

    def _freebusy(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        tmin, tmax = _dt(body["timeMin"]), _dt(body["timeMax"])
        blocks = sorted(
            (s, e) for s, e in self.busy + [(_dt(ev["start"]["dateTime"]), _dt(ev["end"]["dateTime"])) for ev in self.inserted]
            if s < tmax and tmin < e
        )
        resp = load("freebusy")
        resp["timeMin"], resp["timeMax"] = body["timeMin"], body["timeMax"]
        resp["calendars"] = {
            item["id"]: {"busy": [
                {"start": _z(max(s, tmin)), "end": _z(min(e, tmax))}
                for s, e in blocks
            ]}
            for item in body["items"]
        }
        return httpx.Response(200, json=resp)

    def _insert(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        event = copy.deepcopy(load("events_insert"))
        event.update(id=f"gcal-event-{next(self._ids)}", summary=body["summary"], start=body["start"], end=body["end"])
        self.inserted.append(event)
        return httpx.Response(200, json=event)

    def event_tuples(self) -> list[tuple[str, str, datetime, int]]:
        """Los eventos insertados como `FakeCalendar.events`: `(id, title, start, minutes)`."""
        out = []
        for ev in self.inserted:
            start, end = _dt(ev["start"]["dateTime"]), _dt(ev["end"]["dateTime"])
            out.append((ev["id"], ev["summary"], start, int((end - start).total_seconds() // 60)))
        return out
