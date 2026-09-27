"""Corrida real mínima de Fase 1 (1.Q) — la corre Ulises a mano, con sus claves. GASTA PLATA.

Hace 1 Text Search de Google Places (1 rubro × 1 localidad), chequea las webs,
manda 1 batch real de puntuación a Anthropic (Haiku, Batch API), espera a que
termine, guarda los scores y muestra el costo real registrado en `ApiCost`.
Costo esperado: centavos de dólar (≤ 20 leads × ~1.000 tokens con precio de Batch).

No es un test (pytest no lo junta: no se llama `test_*.py`). Se corre así, con
`.env` completo (GOOGLE_PLACES_KEY, ANTHROPIC_API_KEY; TELEGRAM_* solo si se quiere
el brief):

    docker compose up -d postgres redis
    docker compose run --rm web python manage.py migrate
    docker compose run --rm -T \
        -e SMOKE_RUBRO="ferretería" -e SMOKE_LOCALIDAD="Marcos Juárez, Córdoba" \
        web python manage.py shell < tests/e2e/smoke_fase1.py

Variables (todas opcionales):
    SMOKE_RUBRO       rubro a buscar            (default "ferretería")
    SMOKE_LOCALIDAD   localidad con provincia   (default "Marcos Juárez, Córdoba")
    SMOKE_MAX_LEADS   máximo de leads al batch  (default 20)
    SMOKE_POLL_S      segundos entre consultas  (default 60)
    SMOKE_TIMEOUT_MIN minutos de espera máxima  (default 90; el batch sigue y lo
                      cobra `collect_scores` del worker si está levantado)
    SMOKE_TELEGRAM    "1" para mandar el brief real por Telegram al final
"""

import os
import sys
import time
from decimal import Decimal

from django.conf import settings
from django.db.models import Sum
from django.utils import timezone

from apps.leads import places, webcheck
from apps.leads.models import SearchTarget
from apps.llm import tasks as llm_tasks
from apps.llm.models import ScoreBatch
from core import costs
from core.contracts import registry
from core.contracts.types import LeadStatus
from core.costs.models import ApiCost


def say(*args):
    print(*args, flush=True)


def smoke():
    rubro = os.environ.get("SMOKE_RUBRO", "ferretería")
    localidad = os.environ.get("SMOKE_LOCALIDAD", "Marcos Juárez, Córdoba")
    max_leads = int(os.environ.get("SMOKE_MAX_LEADS", "20"))
    poll_s = int(os.environ.get("SMOKE_POLL_S", "60"))
    timeout_min = int(os.environ.get("SMOKE_TIMEOUT_MIN", "90"))

    missing = [k for k in ("GOOGLE_PLACES_KEY", "ANTHROPIC_API_KEY") if not getattr(settings, k, "")]
    if missing:
        say("Faltan claves en .env:", ", ".join(missing))
        sys.exit(1)
    for port in ("lead_repository", "llm_client"):
        if registry.is_fake(port):
            say(f"El puerto {port} usa el fake: revisar JARVIS_PORTS / DJANGO_SETTINGS_MODULE")
            sys.exit(1)

    started = timezone.now()
    say(f"== Smoke Fase 1: '{rubro} en {localidad}' ({started:%Y-%m-%d %H:%M} UTC)")
    say(f"Gasto del mes antes: USD {costs.month_total()} | Places restantes: {places.remaining_requests()}")

    # 1. Una búsqueda de Places (1 request).
    target, _ = SearchTarget.objects.get_or_create(rubro=rubro, localidad=localidad)
    leads = places.run_search(target)
    say(f"Places: {len(leads)} resultados")

    # 2. Chequeo de webs (gratis).
    checks = webcheck.check_leads(leads)
    say(f"Webs chequeadas: {len(checks)}")

    # 3. Un batch real de puntuación (solo leads `nuevo` de esta búsqueda).
    repo = registry.get_lead_repository()
    nuevos = [repo.get(lead.id) for lead in leads]
    nuevos = [lead for lead in nuevos if lead and lead.status == LeadStatus.NUEVO][:max_leads]
    if not nuevos:
        say("No hay leads nuevos para puntuar (¿ya se habían traído?). Costo registrado igual abajo.")
    else:
        batch_id = registry.get_llm_client().score_leads_batch(nuevos)
        ScoreBatch.objects.create(batch_id=batch_id, lead_ids=sorted(lead.id for lead in nuevos))
        say(f"Batch {batch_id} con {len(nuevos)} leads; esperando (cada {poll_s}s, hasta {timeout_min} min)...")
        deadline = time.monotonic() + timeout_min * 60
        while True:
            llm_tasks.collect_scores()
            batch = ScoreBatch.objects.get(batch_id=batch_id)
            if batch.status != ScoreBatch.Status.ABIERTO:
                say(f"Batch {batch.status}: {batch.results_count} scores, {batch.discarded_count} descartados")
                break
            if time.monotonic() > deadline:
                say("Timeout esperando el batch: queda abierto y lo cobra collect_scores del worker.")
                break
            time.sleep(poll_s)
        for lead in sorted((repo.get(l.id) for l in nuevos), key=lambda l: -(l.score or -1)):
            say(f"  {lead.score!s:>4} {lead.servicio_sugerido or '-':<13} {lead.nombre} — {lead.motivo}")

    # 4. Costo real de la corrida.
    rows = ApiCost.objects.filter(fecha__gte=started).order_by("fecha", "id")
    say("\n== ApiCost de esta corrida")
    for row in rows:
        say(f"  {row.proveedor:<14} {row.concepto:<14} USD {row.usd}  {row.metadata}")
    total = rows.aggregate(t=Sum("usd"))["t"] or Decimal("0")
    say(f"TOTAL corrida: USD {total} | Places requests: {rows.filter(proveedor='google_places').count()}")
    say(f"Gasto del mes después: USD {costs.month_total()}")

    # 5. Opcional: brief real por Telegram.
    if os.environ.get("SMOKE_TELEGRAM") == "1":
        from apps.bot.tasks import daily_brief

        say(f"Brief enviado por Telegram: message_id={daily_brief()}")


smoke()
