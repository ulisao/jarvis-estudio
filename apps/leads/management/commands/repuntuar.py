"""Deja listos para re-puntuar los leads que Ulises todavía no trabajó (10.D2).

Solo `sugerido` (puntuado, sin contacto): borra score/motivo/servicio y vuelve a
`nuevo`, que es lo que toma `score_pending`. No llama a la API: después se corre
`score_pending`. Dry-run por defecto; aborta si hay un `ScoreBatch` abierto.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand

from apps.leads.models import Lead
from apps.llm.models import ScoreBatch
from core.contracts.types import LeadStatus


class Command(BaseCommand):
    help = "Limpia el score de leads sugeridos y los vuelve a 'nuevo' (dry-run salvo --aplicar)."

    def add_arguments(self, parser):
        parser.add_argument("--aplicar", action="store_true", help="Escribe (default: dry-run).")

    def handle(self, *args, **opts):
        if ScoreBatch.objects.filter(status=ScoreBatch.Status.ABIERTO).exists():
            self.stdout.write("Hay un batch de puntuación abierto: esperá a collect_scores. No se hizo nada.")
            return
        qs = Lead.objects.filter(status=LeadStatus.SUGERIDO.value)
        n = qs.count()
        if not opts["aplicar"]:
            self.stdout.write(f"Dry-run: {n} leads sugeridos volverían a 'nuevo' sin score. Usá --aplicar.")
            return
        qs.update(
            status=LeadStatus.NUEVO.value, score=None, motivo="", servicio_sugerido=None, next_action_at=None
        )
        self.stdout.write(f"Re-puntuación lista: {n} leads vueltos a 'nuevo'. Corré score_pending.")
