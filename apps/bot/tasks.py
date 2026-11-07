"""Tareas Celery del bot.

`daily_brief` (brief unificado, 4.T1) corre lunes a viernes 07:30 (America/Argentina/Cordoba);
la entrada de `beat_schedule` está en `core/` (la mantiene el Despachante).
"""

from __future__ import annotations

import logging

from celery import shared_task
from django.utils import timezone

from core.contracts import registry

from . import brief, unified

log = logging.getLogger(__name__)


@shared_task(bind=True, name="apps.bot.tasks.daily_brief", max_retries=3, default_retry_delay=300)
def daily_brief(self) -> int | None:
    """Manda el brief unificado a Ulises. Devuelve el `message_id` (o None si falló el envío).
    Si Telegram falla, el worker lo reintenta hasta 3 veces cada 5 minutos."""
    now = timezone.now()
    try:
        text, buttons = unified.build_unified_brief(now)
    except Exception:  # no debería pasar (cada sección se protege): avisar igual
        log.exception("daily_brief: no se pudo armar el brief")
        text = "\n\n".join(
            [unified.header(now), "⚠️ No pude armar el brief hoy (mirá los logs).", brief.budget_line(now)]
        )
        buttons = None
    try:
        return registry.get_notifier().send(text, buttons).message_id
    except Exception as exc:
        log.exception("daily_brief: no se pudo enviar el brief")
        # Llamada directa (tests, shell) o sin reintentos: como siempre, None.
        if self.request.called_directly or self.request.retries >= self.max_retries:
            return None
        raise self.retry(exc=exc)


NATURAL_DEDUP_TTL =60 * 60 * 24  # Telegram reintenta durante horas como mucho; 24 h sobra
NATURAL_ERROR = "⚠️ No pude procesar tu mensaje. Probá de nuevo en un rato o usá los comandos (/help)."


@shared_task(name="apps.bot.tasks.process_natural_text", ignore_result=True)
def process_natural_text(update_id: int | None, chat_id: int, message_id: int | None, text: str) -> None:
    """Lenguaje natural (4.T2) fuera del request del webhook (4.T3): clasifica con Haiku,
    ejecuta la acción y responde. Idempotente por `update_id` (o `chat:message_id`): una
    reentrega de Telegram no repite la llamada paga. Nunca reintenta (cada intento cuesta
    plata): si falla algo inesperado, loguea y avisa con un mensaje corto."""
    from django.core.cache import cache

    from .router import router
    from .telegram_api import OwnerBot

    import hashlib

    ident = update_id if update_id is not None else f"{chat_id}:{message_id}"
    # el hash del texto distingue mensajes distintos que comparten ids (fixtures); un reintento
    # real de Telegram trae el mismo update_id y el mismo texto
    digest = hashlib.sha1(text.encode()).hexdigest()[:12]
    if not cache.add(f"bot:nl:done:{ident}:{digest}", 1, NATURAL_DEDUP_TTL):
        log.info("process_natural_text: update %s ya procesado, se ignora", ident)
        return
    update = {
        "update_id": update_id,
        "message": {"message_id": message_id, "chat": {"id": chat_id, "type": "private"}, "text": text},
    }
    try:
        router.dispatch(update)
    except Exception:
        log.exception("process_natural_text: falló el update %s", ident)
        try:
            OwnerBot().send_message(NATURAL_ERROR, None, silent=False)
        except Exception:
            log.exception("process_natural_text: no se pudo avisar el error")
