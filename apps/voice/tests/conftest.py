from unittest import mock

import pytest


@pytest.fixture(autouse=True)
def send_task(monkeypatch):
    """`current_app.send_task` mockeado: nada sale a Celery desde los tests de voz."""
    app = mock.Mock()
    monkeypatch.setattr("apps.voice.report.current_app", app)
    return app.send_task
