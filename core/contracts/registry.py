"""Registro de implementaciones activas de cada puerto.

Cada agente obtiene lo que necesita con `get_<puerto>()` y nunca importa la
implementación de otro. Qué implementación se usa lo decide
`settings.JARVIS_PORTS`, un dict `{puerto: "ruta.dotted.a.ClaseOFactory"}`; lo
que no está configurado (o vacío) cae al fake de `core.contracts.fakes`.

La clase/factory se llama sin argumentos y la instancia se cachea por proceso.
En tests: `override(puerto, instancia)` (context manager) o `reset()`.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from importlib import import_module
from typing import Any, Callable, Iterator

from . import fakes
from .ports import (
    CalendarPort,
    CallLog,
    InstagramPhotoStore,
    InstagramSource,
    LeadRepository,
    LLMClient,
    Notifier,
    PersonalContext,
    PiezaRenderer,
    PersonalWriter,
    ServiceBuilder,
    WorkPlanWriter,
)

PORTS: dict[str, type] = {
    "lead_repository": LeadRepository,
    "llm_client": LLMClient,
    "notifier": Notifier,
    "calendar": CalendarPort,
    "personal_context": PersonalContext,
    "personal_writer": PersonalWriter,
    "call_log": CallLog,
    "service_builder": ServiceBuilder,
    "instagram_source": InstagramSource,
    "instagram_photo_store": InstagramPhotoStore,
    "work_plan_writer": WorkPlanWriter,
    "pieza_renderer": PiezaRenderer,
}


def _fake_personal_writer() -> Any:
    # Si el contexto personal también es fake, compartir la instancia: lo que se
    # escribe con add_item aparece en today_items / week_deadlines.
    ctx = get("personal_context")
    return ctx if isinstance(ctx, fakes.FakePersonalContext) else fakes.FakePersonalContext()


FALLBACKS: dict[str, Callable[[], Any]] = {
    "lead_repository": fakes.FakeLeadRepository,
    "llm_client": fakes.FakeLLMClient,
    "notifier": fakes.FakeNotifier,
    "calendar": fakes.FakeCalendar,
    "personal_context": fakes.FakePersonalContext,
    "personal_writer": _fake_personal_writer,
    "call_log": fakes.FakeCallLog,
    "service_builder": lambda: fakes.FakeServiceBuilder(
        repo=get("lead_repository"), llm=get("llm_client")
    ),
    "instagram_source": fakes.FakeInstagramSource,
    "instagram_photo_store": fakes.FakeInstagramPhotoStore,
    "work_plan_writer": fakes.FakeWorkPlanWriter,
    "pieza_renderer": fakes.FakePiezaRenderer,
}

_instances: dict[str, Any] = {}
_lock = threading.RLock()


def _configured() -> dict[str, str]:
    try:
        from django.conf import settings

        return dict(getattr(settings, "JARVIS_PORTS", {}) or {})
    except Exception:  # Django no instalado o sin configurar: todo fake
        return {}


def _import(path: str) -> Callable[[], Any]:
    module_name, _, attr = path.rpartition(".")
    if not module_name:
        raise ImportError(f"ruta inválida para JARVIS_PORTS: {path!r}")
    return getattr(import_module(module_name), attr)


def get(port: str) -> Any:
    """Instancia activa del puerto (configurada o fake)."""
    if port not in PORTS:
        raise KeyError(f"puerto desconocido: {port!r}; válidos: {sorted(PORTS)}")
    with _lock:
        if port not in _instances:
            path = _configured().get(port)
            factory = _import(path) if path else FALLBACKS[port]
            instance = factory()
            if not isinstance(instance, PORTS[port]):
                raise TypeError(f"{path or factory!r} no cumple el Protocol {PORTS[port].__name__}")
            _instances[port] = instance
        return _instances[port]


def is_fake(port: str) -> bool:
    """True si el puerto usa el fake (no hay ruta en `JARVIS_PORTS`)."""
    return not _configured().get(port)


@contextmanager
def override(port: str, instance: Any) -> Iterator[Any]:
    """Usa `instance` para `port` dentro del bloque (tests)."""
    if port not in PORTS:
        raise KeyError(port)
    with _lock:
        missing = object()
        previous = _instances.get(port, missing)
        _instances[port] = instance
    try:
        yield instance
    finally:
        with _lock:
            if previous is missing:
                _instances.pop(port, None)
            else:
                _instances[port] = previous


def reset() -> None:
    """Olvida todas las instancias cacheadas (la próxima `get` crea nuevas)."""
    with _lock:
        _instances.clear()


def get_lead_repository() -> LeadRepository:
    return get("lead_repository")


def get_llm_client() -> LLMClient:
    return get("llm_client")


def get_notifier() -> Notifier:
    return get("notifier")


def get_calendar() -> CalendarPort:
    return get("calendar")


def get_personal_context() -> PersonalContext:
    return get("personal_context")


def get_personal_writer() -> PersonalWriter:
    return get("personal_writer")


def get_call_log() -> CallLog:
    return get("call_log")


def get_service_builder() -> ServiceBuilder:
    return get("service_builder")


def get_instagram_source() -> InstagramSource:
    return get("instagram_source")


def get_instagram_photo_store() -> InstagramPhotoStore:
    return get("instagram_photo_store")


def get_work_plan_writer() -> WorkPlanWriter:
    return get("work_plan_writer")


def get_pieza_renderer() -> PiezaRenderer:
    return get("pieza_renderer")
