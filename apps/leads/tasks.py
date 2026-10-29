"""Job semanal de prospección (1.D4).

`apps.leads.tasks.prospect_weekly` corre los domingos 02:00 (America/Argentina/Cordoba);
la entrada de `CELERY_BEAT_SCHEDULE` la agrega el Despachante en `core/`. También la
dispara `/buscar ahora` (Telegram) por nombre con `send_task`.

Orden de la corrida (`run_prospection`):

1. Text Search de cada `SearchTarget` activo (`places.run_search`, upsert por
   `place_id`: los leads creados quedan `nuevo`; los existentes conservan estado y score).
   Con Apify (`LEADS_SOURCE = "apify"`) no corren todas: rotan (`busquedas_de_la_semana`), las
   que hace más que no corren primero, hasta `PROSPECCION_LUGARES_SEMANALES` lugares.
2. Refresco por `place_id` (Place Details) de los leads con `refreshed_at` de más de
   `REFRESH_DAYS` días, mientras queden más de `REFRESH_MIN_REMAINING` requests del mes.
   Un 404 de Google (el lugar ya no existe) -> `_forget_place`.
3. Chequeo de web (`webcheck.check_leads`) de los leads tocados en la corrida sin
   `web_check`, con `checked_at` de más de `WEBCHECK_DAYS` días o con la web cambiada.

Idempotente: correrla dos veces no duplica leads ni pisa estados; la segunda no
refresca ni chequea de nuevo (todo quedó al día), solo repite las búsquedas.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta
from typing import Any

from celery import shared_task
from django.conf import settings
from django.core.cache import cache
from django.db.models import F, Max
from django.utils import timezone

from core.contracts import types as ct
from core.contracts.ports import BudgetExceeded

from . import maps_apify, places, webcheck
from .models import Lead, SearchTarget
from .repository import DjangoLeadRepository

logger = logging.getLogger(__name__)

TASK_NAME = "apps.leads.tasks.prospect_weekly"
LOCK_KEY = "prospect_weekly_lock"
LOCK_TIMEOUT_S = 3 * 60 * 60
REFRESH_DAYS = 30
WEBCHECK_DAYS = 30
REFRESH_MIN_REMAINING = 50  # margen de requests de Places que el refresco no toca
DEFAULT_LUGARES_SEMANALES = 70  # `PROSPECCION_LUGARES_SEMANALES`: lo que Ulises llega a contactar

# Estados en los que Ulises todavía no habló con el comercio: si Google ya no lo
# conoce, se descarta. En contactado/reunion/cliente se conserva el estado.
_DISCARD_ON_404 = {
    ct.LeadStatus.NUEVO.value,
    ct.LeadStatus.SUGERIDO.value,
    ct.LeadStatus.CONTACTAR.value,
    ct.LeadStatus.MAS_TARDE.value,
}


def _empty_summary() -> dict[str, Any]:
    return {
        "busquedas": 0,
        "busquedas_total": 0,
        "leads_nuevos": 0,
        "refrescados": 0,
        "no_encontrados": 0,
        "refresco_pendiente": 0,
        "chequeados": 0,
        "places_restantes": None,
        "fuente": "places",
        "cortado": None,  # None | "cupo" | "no_configurado"
        "errores": [],
        "salteados": 0,  # filas que no se pudieron leer o guardar (la corrida sigue igual)
    }


# --- 404: el lugar ya no existe -------------------------------------------------


def _forget_place(lead_id: int, repo: DjangoLeadRepository) -> None:
    """Google ya no conoce el `place_id`.

    Los términos de Places no permiten conservar datos de lugares que ya no existen:
    se borran los datos que solo vienen de Google (rating, reseñas, types) y el
    `place_id` (así no se vuelve a consultar cada semana). Nombre, teléfono,
    dirección y web quedan como dato del CRM. Si el lead no pasó de `contactar`, queda
    `descartado`. Siempre deja una interacción `estado` con el `place_id` viejo.
    """
    lead = Lead.objects.filter(pk=lead_id).first()
    if lead is None:
        return
    old_place_id, old_status = lead.place_id, lead.status
    lead.place_id = None
    lead.rating = None
    lead.user_rating_count = None
    lead.types = []
    lead.refreshed_at = timezone.now()
    discard = old_status in _DISCARD_ON_404
    if discard:
        lead.status = ct.LeadStatus.DESCARTADO.value
    lead.save()
    text = "Google Places ya no encuentra este lugar (404): se borraron sus datos de Google"
    text += "; lead descartado." if discard else f"; se conserva el estado '{old_status}'."
    repo.add_interaction(
        lead_id, ct.InteractionKind.ESTADO, text, place_id=old_place_id, status_anterior=old_status
    )
    logger.info("prospect_weekly: lead %s (%s) ya no existe en Places", lead_id, old_place_id)


# --- Chequeo de web -------------------------------------------------------------


def _parse_dt(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    return dt if dt.tzinfo else None


def needs_webcheck(lead: Lead, now: datetime) -> bool:
    """Sin `web_check`, vencido (> WEBCHECK_DAYS días) o hecho sobre otra web."""
    check = lead.web_check or {}
    if not check:
        return True
    checked_at = _parse_dt(check.get("checked_at"))
    if checked_at is None or checked_at < now - timedelta(days=WEBCHECK_DAYS):
        return True
    web = (lead.web or "").strip()
    if bool(web) != bool(check.get("exists")):
        return True
    return bool(web) and check.get("url") != web


# --- Rotación de búsquedas (Apify) ----------------------------------------------


def cantidad_de_busquedas(activas: int, por_busqueda: int, lugares: int) -> int:
    """Cuántas búsquedas entran en `lugares` con `por_busqueda` lugares cada una: al menos una y
    nunca más que las activas; `lugares <= 0` no busca. `/buscar ahora` repite la cuenta (un test
    las mantiene iguales: el bot no importa `apps.leads`)."""
    if activas <= 0 or lugares <= 0:
        return 0
    return min(activas, max(1, lugares // max(1, por_busqueda)))


def busquedas_de_la_semana(por_busqueda: int, lugares: int | None = None) -> tuple[list[SearchTarget], int]:
    """Las búsquedas activas que tocan en esta corrida y cuántas activas hay.

    Rotan: primero las que nunca corrieron y después las que hace más que no corren
    (`last_run_at`, que `run_targets` marca solo si la corrida salió bien: una que falla deja las
    mismas para la próxima), hasta `lugares` (default `PROSPECCION_LUGARES_SEMANALES`). Con 66
    activas y 14 por semana, todas pasan en 5 semanas.
    """
    if lugares is None:
        lugares = int(getattr(settings, "PROSPECCION_LUGARES_SEMANALES", DEFAULT_LUGARES_SEMANALES))
    activas = SearchTarget.objects.filter(activo=True)
    total = activas.count()
    n = cantidad_de_busquedas(total, por_busqueda, lugares)
    elegidas = list(activas.order_by(F("last_run_at").asc(nulls_first=True), "id")[:n])
    return elegidas, total


# --- Corrida --------------------------------------------------------------------


def leads_source() -> str:
    """`settings.LEADS_SOURCE`: `"apify"` (default) o `"places"`."""
    return "places" if str(getattr(settings, "LEADS_SOURCE", "apify")).lower() == "places" else "apify"


def run_prospection(
    *,
    client: places.PlacesClient | None = None,
    apify_client: maps_apify.ApifyMapsClient | None = None,
    **webcheck_kwargs: Any,
) -> dict[str, Any]:
    """Corre búsquedas + refresco + chequeo de web. Sin lock (lo pone la tarea).

    La fuente sale de `settings.LEADS_SOURCE`. Con `"apify"` hay UNA corrida del actor para
    todas las búsquedas y no se refrescan leads viejos (re-scrapear cuesta). `client`
    (Places), `apify_client` y `webcheck_kwargs` (p. ej. `client=` de httpx) se inyectan en tests.
    """
    if leads_source() == "apify":
        return _run_prospection_apify(apify_client, **webcheck_kwargs)
    summary = _empty_summary()
    repo = DjangoLeadRepository()
    client = client or places.PlacesClient()
    now = timezone.now()
    max_id_before = Lead.objects.aggregate(m=Max("id"))["m"] or 0
    touched: set[int] = set()

    # 1. Búsquedas.
    targets = list(SearchTarget.objects.filter(activo=True).order_by("id"))
    summary["busquedas_total"] = len(targets)
    for target in targets:
        try:
            leads = places.run_search(target, client=client, repo=repo)
        except places.PlacesNotConfigured:
            logger.warning("prospect_weekly: falta GOOGLE_PLACES_KEY; no se prospecta")
            summary["cortado"] = "no_configurado"
            return summary
        except BudgetExceeded as exc:  # incluye PlacesQuotaExceeded
            logger.warning("prospect_weekly: se corta en las búsquedas: %s", exc)
            summary["cortado"] = "cupo"
            break
        except places.PlacesError as exc:
            logger.warning("prospect_weekly: falló la búsqueda %s: %s", target, exc)
            summary["errores"].append(f"búsqueda {target}: {exc}")
            continue
        except Exception as exc:  # lo inesperado tampoco corta las demás búsquedas ni el resumen
            logger.exception("prospect_weekly: error inesperado en la búsqueda %s", target)
            summary["errores"].append(f"búsqueda {target}: {type(exc).__name__}")
            continue
        summary["busquedas"] += 1
        touched.update(lead.id for lead in leads)
    summary["leads_nuevos"] = Lead.objects.filter(id__gt=max_id_before).count()
    summary["salteados"] += getattr(client, "last_salteados", 0)

    # 2. Refresco de leads viejos por place_id.
    stale = repo.stale(REFRESH_DAYS, now=now)
    if summary["cortado"] is None:
        for i, lead in enumerate(stale):
            if places.remaining_requests() <= REFRESH_MIN_REMAINING:
                logger.info("prospect_weekly: refresco frenado por margen de cupo")
                summary["refresco_pendiente"] = len(stale) - i
                break
            try:
                refreshed = places.refresh_place(lead.place_id, client=client, repo=repo)
            except places.PlacesNotConfigured:  # sin targets activos no saltó arriba
                logger.warning("prospect_weekly: falta GOOGLE_PLACES_KEY; no se refresca")
                summary["cortado"] = "no_configurado"
                return summary
            except BudgetExceeded as exc:
                logger.warning("prospect_weekly: se corta en el refresco: %s", exc)
                summary["cortado"] = "cupo"
                summary["refresco_pendiente"] = len(stale) - i
                break
            except places.PlacesError as exc:
                logger.warning("prospect_weekly: falló el refresco de %s: %s", lead.place_id, exc)
                summary["errores"].append(f"refresco {lead.place_id}: {exc}")
                continue
            except Exception as exc:
                logger.exception("prospect_weekly: error inesperado refrescando %s", lead.place_id)
                summary["errores"].append(f"refresco {lead.place_id}: {type(exc).__name__}")
                continue
            if refreshed is None:
                _forget_place(lead.id, repo)
                summary["no_encontrados"] += 1
            else:
                summary["refrescados"] += 1
                touched.add(refreshed.id)
    else:
        summary["refresco_pendiente"] = len(stale)

    _webcheck(touched, now, summary, webcheck_kwargs)

    summary["places_restantes"] = places.remaining_requests()
    return summary


def _webcheck(touched: set[int], now: datetime, summary: dict[str, Any], webcheck_kwargs: dict[str, Any]) -> None:
    """Chequeo de web (no gasta Places ni Apify: corre aunque se haya cortado por cupo)."""
    to_check = [lead.id for lead in Lead.objects.filter(id__in=touched).order_by("id") if needs_webcheck(lead, now)]
    if to_check:
        try:
            summary["chequeados"] = len(webcheck.check_leads(to_check, **webcheck_kwargs))
        except Exception as exc:  # webcheck no debería lanzar; si lo hace, no tirar la corrida
            logger.exception("prospect_weekly: falló el chequeo de webs")
            summary["errores"].append(f"webcheck: {exc}")


def _run_prospection_apify(apify_client: maps_apify.ApifyMapsClient | None, **webcheck_kwargs: Any) -> dict[str, Any]:
    """Fuente Apify: una corrida para las búsquedas de la semana (rotan); sin refresco de leads viejos."""
    summary = _empty_summary()
    summary["fuente"] = "apify"
    repo = DjangoLeadRepository()
    now = timezone.now()
    max_id_before = Lead.objects.aggregate(m=Max("id"))["m"] or 0
    touched: set[int] = set()

    apify_client = apify_client or maps_apify.ApifyMapsClient()
    por_busqueda = int(getattr(apify_client, "max_per_search", maps_apify.DEFAULT_MAX_PER_SEARCH))
    targets, summary["busquedas_activas"] = busquedas_de_la_semana(por_busqueda)
    summary["busquedas_total"] = len(targets)
    if targets:
        try:
            leads = maps_apify.run_targets(targets, client=apify_client, repo=repo)
        except maps_apify.ApifyMapsNotConfigured:
            logger.warning("prospect_weekly: falta APIFY_TOKEN; no se prospecta")
            summary["cortado"] = "no_configurado"
            return summary
        except BudgetExceeded as exc:
            logger.warning("prospect_weekly: Apify cortado por presupuesto: %s", exc)
            summary["cortado"] = "cupo"
        except maps_apify.ApifyMapsError as exc:
            logger.warning("prospect_weekly: falló la corrida de Apify: %s", exc)
            summary["errores"].append(f"apify: {exc}")
        except Exception as exc:  # lo inesperado queda en errores y el resumen sale igual
            logger.exception("prospect_weekly: error inesperado en la corrida de Apify")
            summary["errores"].append(f"apify: {type(exc).__name__}")
        else:
            summary["busquedas"] = len(targets)
            summary["descartados_fuera_de_zona"] = getattr(apify_client, "last_descartados", 0)
            summary["salteados"] = getattr(apify_client, "last_salteados", 0)
            touched.update(lead.id for lead in leads)
    summary["leads_nuevos"] = Lead.objects.filter(id__gt=max_id_before).count()

    # No se refrescan leads viejos: re-scrapear cuesta plata.
    _webcheck(touched, now, summary, webcheck_kwargs)
    return summary


def format_summary(summary: dict[str, Any]) -> str:
    """Texto corto para Telegram."""
    if summary.get("fatal"):
        return (
            f"🔎 Prospección semanal: se cortó por un error ({summary['fatal']}). "
            "Mirá los logs del worker; lo que se guardó antes del error queda."
        )
    apify = summary.get("fuente") == "apify"
    if summary.get("cortado") == "no_configurado":
        falta = "APIFY_TOKEN" if apify else "GOOGLE_PLACES_KEY"
        return f"🔎 Prospección semanal: no corrió, falta {falta} en .env."
    if apify:
        busquedas = f"Búsquedas: {summary['busquedas']}/{summary['busquedas_total']}"
        if (summary.get("busquedas_activas") or 0) > summary["busquedas_total"]:
            busquedas += f" (rotan entre {summary['busquedas_activas']} activas)"
        lines = [
            "🔎 Prospección semanal",
            busquedas,
            f"Leads nuevos: {summary['leads_nuevos']}",
            f"Webs chequeadas: {summary['chequeados']}",
        ]
        if summary.get("descartados_fuera_de_zona"):
            lines.append(f"Descartados fuera de zona: {summary['descartados_fuera_de_zona']}")
        if summary.get("salteados"):
            lines.append(f"Salteados (datos rotos): {summary['salteados']}")
        if summary["cortado"] == "cupo":
            lines.append("⚠️ No corrió: el presupuesto del mes no alcanza (core.costs).")
        if summary["errores"]:
            lines.append(f"⚠️ Errores: {len(summary['errores'])} (ver logs)")
        return "\n".join(lines)
    lines = [
        "🔎 Prospección semanal",
        f"Búsquedas: {summary['busquedas']}/{summary['busquedas_total']}",
        f"Leads nuevos: {summary['leads_nuevos']}",
        f"Refrescados: {summary['refrescados']}"
        + (f" (ya no existen: {summary['no_encontrados']})" if summary["no_encontrados"] else ""),
        f"Webs chequeadas: {summary['chequeados']}",
        f"Requests de Places que quedan este mes: {summary['places_restantes']}",
    ]
    if summary["refresco_pendiente"]:
        lines.append(f"Refrescos pendientes: {summary['refresco_pendiente']}")
    if summary.get("salteados"):
        lines.append(f"Salteados (datos rotos): {summary['salteados']}")
    if summary["cortado"] == "cupo":
        lines.append("⚠️ Se cortó por cupo de Places o presupuesto del mes.")
    if summary["errores"]:
        lines.append(f"⚠️ Errores: {len(summary['errores'])} (ver logs)")
    return "\n".join(lines)


def _notify(summary: dict[str, Any]) -> None:
    from core.contracts.registry import get_notifier

    try:
        get_notifier().send(format_summary(summary))
    except Exception:
        logger.exception("prospect_weekly: no se pudo mandar el resumen")


# Apify (hasta APIFY_MAPS_TIMEOUT_S, 20 min) + chequeo de webs (hasta 25 s cada una): por debajo
# del lock de 3 h.
@shared_task(name=TASK_NAME, soft_time_limit=9000, time_limit=9300)
def prospect_weekly() -> dict[str, Any]:
    """Tarea Celery. Devuelve el resumen de la corrida (o `{"skipped": "lock"}`)."""
    token = uuid.uuid4().hex
    if not cache.add(LOCK_KEY, token, timeout=LOCK_TIMEOUT_S):
        logger.warning("prospect_weekly: ya hay una corrida en curso (lock); se sale")
        return {"skipped": "lock"}
    try:
        summary = run_prospection()
    except Exception as exc:  # el resumen sale igual: si no, Ulises no se entera de que falló
        logger.exception("prospect_weekly: la corrida se cortó")
        summary = {**_empty_summary(), "fuente": leads_source(), "fatal": type(exc).__name__}
    finally:
        if cache.get(LOCK_KEY) == token:
            cache.delete(LOCK_KEY)
    logger.info("prospect_weekly: %s", summary)
    _notify(summary)
    return summary
