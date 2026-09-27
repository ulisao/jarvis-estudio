"""`CallLog` real sobre el modelo `apps.voice.models.Call` (2.V3).

Registrar en `settings.JARVIS_PORTS["call_log"] = "apps.voice.call_log.DjangoCallLog"`.
Solo se listan llamadas con reporte (`reportado=True`): las provisionales que creó una
tool-call quedan fuera hasta que llega el `end-of-call-report`.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.db import transaction

from core.contracts import Call, ensure_aware

from .models import Call as CallModel


def to_contract(obj: CallModel) -> Call:
    return Call(
        id=obj.pk,
        vapi_call_id=obj.vapi_call_id,
        duracion_seg=int(obj.duracion_seg or 0),
        costo_usd=Decimal(obj.costo_usd or 0),
        resultado=obj.resultado,
        resumen=obj.resumen,
        lead_id=obj.lead_id,
        transcript_url=obj.transcript_url,
        nombre=obj.nombre,
        telefono=obj.telefono,
        callback_pendiente=obj.callback_pendiente,
        created_at=obj.created_at,
    )


def call_dict(call: Call) -> dict[str, Any]:
    """Formato acordado con el Agente Telegram para `apps.bot.tasks.notify_call_summary`."""
    return {
        "id": call.id,
        "vapi_call_id": call.vapi_call_id,
        "duracion_seg": int(call.duracion_seg),
        "costo_usd": str(call.costo_usd),
        "resultado": call.resultado,
        "resumen": call.resumen,
        "lead_id": call.lead_id,
        "transcript_url": call.transcript_url,
        "nombre": call.nombre,
        "telefono": call.telefono,
        "callback_pendiente": bool(call.callback_pendiente),
        "created_at": call.created_at.isoformat() if call.created_at else None,
    }


class DjangoCallLog:
    """`CallLog` con Django ORM. `record` es idempotente por `vapi_call_id`."""

    def record(self, call: Call) -> Call:
        ensure_aware(call.created_at, "created_at")
        fields = dict(
            duracion_seg=int(call.duracion_seg or 0),
            costo_usd=Decimal(call.costo_usd or 0),
            resultado=call.resultado or "",
            resumen=call.resumen or "",
            lead_id=call.lead_id,
            transcript_url=call.transcript_url or "",
            nombre=call.nombre or "",
            telefono=call.telefono or "",
            callback_pendiente=bool(call.callback_pendiente),
            reportado=True,
        )
        with transaction.atomic():
            obj, created = CallModel.objects.select_for_update().get_or_create(
                vapi_call_id=call.vapi_call_id, defaults=fields
            )
            if created:
                if call.created_at is not None:
                    obj.created_at = call.created_at
                    obj.save(update_fields=["created_at"])
            else:
                for name, value in fields.items():
                    setattr(obj, name, value)
                obj.save()
        obj.refresh_from_db()
        return to_contract(obj)

    def recent(self, n: int = 10) -> list[Call]:
        qs = CallModel.objects.filter(reportado=True).order_by("-created_at", "-id")[:n]
        return [to_contract(c) for c in qs]

    def pending_callbacks(self) -> list[Call]:
        qs = CallModel.objects.filter(reportado=True, callback_pendiente=True).order_by(
            "created_at", "id"
        )
        return [to_contract(c) for c in qs]
