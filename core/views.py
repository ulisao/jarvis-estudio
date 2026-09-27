"""Vistas de infraestructura del proyecto (no de negocio)."""

from django.http import JsonResponse
from django.views.decorators.http import require_GET


@require_GET
def healthz(request):
    """Liveness para el túnel y monitoreo: 200 si Django atiende. Sin DB, sin auth."""
    return JsonResponse({"status": "ok"})
