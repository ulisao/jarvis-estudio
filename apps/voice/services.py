from django.utils import timezone

from apps.voice.models import Call


def resolve_callback(call_id: int) -> bool:
    """Marca un callback como devuelto. Idempotente.

    Devuelve True solo si había un callback pendiente y se resolvió; False si la
    llamada no existe o ya estaba resuelta (no pisa `callback_resuelto_en`).
    """
    updated = Call.objects.filter(pk=call_id, callback_pendiente=True).update(
        callback_pendiente=False,
        callback_resuelto_en=timezone.now(),
        updated_at=timezone.now(),
    )
    return updated > 0
