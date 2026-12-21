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

Instagram automático (leads-ig): después del resumen, `prospect_weekly` encadena una tarea
`enriquecer_instagram` por cada lead tocado que no esté descartado ni buscado antes (de a una: el
otro worker queda libre para las consultas) y al final `resumen_instagram`, que manda por Telegram
cuántos quedaron confirmados, dudosos, no encontrados y con error, y lo que gastó Apify.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections import Counter
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from celery import chain, shared_task
from django.conf import settings
from django.core.cache import cache
from django.db.models import F, Max
from django.utils import timezone

from core import costs
from core.contracts import types as ct
from core.contracts.ports import BudgetExceeded, InstagramError

from . import ig_enriquecer, maps_apify, places, webcheck
from .google_apify import GoogleSearchError, GoogleSearchNotConfigured
from .instagram import InstagramNotConfigured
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
    """Sin `web_check`, vencido (> WEBCHECK_DAYS días), hecho sobre otra web o de antes de que se
    guardara el Instagram enlazado (`"instagram"`, leads-ig: repetirlo es gratis y evita pagar Google)."""
    check = lead.web_check or {}
    if not check:
        return True
    checked_at = _parse_dt(check.get("checked_at"))
    if checked_at is None or checked_at < now - timedelta(days=WEBCHECK_DAYS):
        return True
    web = (lead.web or "").strip()
    if bool(web) != bool(check.get("exists")):
        return True
    return bool(web) and (check.get("url") != web or "instagram" not in check)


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
    summary["tocados"] = sorted(touched)  # para el Instagram automático; `prospect_weekly` lo saca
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
    summary["tocados"] = sorted(touched)  # para el Instagram automático; `prospect_weekly` lo saca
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
        lines += _lineas_instagram(summary)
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
    lines += _lineas_instagram(summary)
    if summary["cortado"] == "cupo":
        lines.append("⚠️ Se cortó por cupo de Places o presupuesto del mes.")
    if summary["errores"]:
        lines.append(f"⚠️ Errores: {len(summary['errores'])} (ver logs)")
    return "\n".join(lines)


def _lineas_instagram(summary: dict[str, Any]) -> list[str]:
    ig = summary.get("instagram") or {}
    if ig.get("en_cola"):
        return [f"📸 Instagram: lo busco en {ig['en_cola']} leads; te aviso cuando termine."]
    if ig.get("no_configurado"):
        return ["📸 Instagram: no lo busco, falta APIFY_TOKEN en .env."]
    return []


def _send(text: str) -> None:
    from core.contracts.registry import get_notifier

    try:
        get_notifier().send(text)
    except Exception:
        logger.exception("leads: no se pudo mandar el aviso por Telegram")


def _notify(summary: dict[str, Any]) -> None:
    _send(format_summary(summary))


# Apify (hasta APIFY_MAPS_TIMEOUT_S, 20 min) + chequeo de webs (hasta 25 s cada una): por debajo
# del lock de 3 h.
@shared_task(name=TASK_NAME, soft_time_limit=9000, time_limit=9300)
def prospect_weekly() -> dict[str, Any]:
    """Tarea Celery. Devuelve el resumen de la corrida (o `{"skipped": "lock"}` / `{"skipped": "pausa"}`)."""
    if not getattr(settings, "LEADS_ACTIVO", True):
        logger.info("prospect_weekly: leads en pausa (LEADS_ACTIVO=false); no se busca")
        return {"skipped": "pausa"}
    token = uuid.uuid4().hex
    if not cache.add(LOCK_KEY, token, timeout=LOCK_TIMEOUT_S):
        logger.warning("prospect_weekly: ya hay una corrida en curso (lock); se sale")
        return {"skipped": "lock"}
    inicio = timezone.now()
    try:
        summary = run_prospection()
    except Exception as exc:  # el resumen sale igual: si no, Ulises no se entera de que falló
        logger.exception("prospect_weekly: la corrida se cortó")
        summary = {**_empty_summary(), "fuente": leads_source(), "fatal": type(exc).__name__}
    finally:
        if cache.get(LOCK_KEY) == token:
            cache.delete(LOCK_KEY)
    tocados = summary.pop("tocados", [])
    try:
        para_instagram = _leads_para_instagram(tocados)
    except Exception:  # el resumen de la prospección sale igual
        logger.exception("prospect_weekly: no se pudo armar la lista del Instagram automático")
        para_instagram = []
    con_token = bool(getattr(settings, "APIFY_TOKEN", ""))
    if para_instagram:
        summary["instagram"] = {"en_cola" if con_token else "no_configurado": len(para_instagram)}
    logger.info("prospect_weekly: %s", summary)
    _notify(summary)
    if para_instagram and con_token:
        _encolar_instagram(para_instagram, inicio)
    return summary


# --- Instagram automático (leads-ig) ----------------------------------------------

IG_TASK_NAME = "apps.leads.tasks.enriquecer_instagram"
IG_RESUMEN_TASK_NAME = "apps.leads.tasks.resumen_instagram"
IG_LOCK_KEY = "leads:ig:lock:{lead_id}"
IG_LOCK_TIMEOUT_S = 15 * 60
IG_CORRIDA_KEY = "leads:ig:corrida:{corrida}:{lead_id}"
IG_CORRIDA_TTL_S = 3 * 24 * 60 * 60
# Estados que no son error en el resumen; cualquier otro (o un lead sin resultado) cuenta como error.
_IG_CONOCIDOS = ("confirmado", "dudoso", "no_encontrado", "sin_presupuesto", "no_configurado", "salteado", "en_curso")


def _leads_para_instagram(tocados: list[int]) -> list[int]:
    """Los leads tocados que no están descartados ni se buscaron antes, por id."""
    if not tocados or not getattr(settings, "IG_AUTO_ACTIVO", True):
        return []
    qs = Lead.objects.filter(pk__in=tocados).exclude(status=ct.LeadStatus.DESCARTADO.value).order_by("id")
    return [lead.pk for lead in qs.only("pk", "instagram_perfil") if not ig_enriquecer.ya_enriquecido(lead)]


def _encadenar(firmas: list[Any]) -> None:
    chain(*firmas).apply_async()


def _encolar_instagram(lead_ids: list[int], inicio: datetime) -> None:
    """Una tarea por lead, encadenadas (de a una: el otro worker sigue libre para las consultas) y el
    resumen al final. Cada tarea atrapa sus errores, así uno que falla no corta la cadena."""
    corrida = uuid.uuid4().hex[:12]
    firmas = [enriquecer_instagram.si(lead_id, corrida=corrida) for lead_id in lead_ids]
    firmas.append(resumen_instagram.si(lead_ids, corrida, inicio.isoformat()))
    try:
        _encadenar(firmas)
    except Exception:
        logger.exception("prospect_weekly: no se pudo encolar el Instagram automático")
        _send("⚠️ No pude encolar la búsqueda de Instagram de los leads de la semana (¿Redis/worker?). Mirá los logs.")


def _md(texto: Any) -> str:
    """Escapa lo que rompe el Markdown de Telegram (usuarios y nombres con `_` o `*`)."""
    return re.sub(r"([_*`\[])", r"\\\1", str(texto or ""))


def _usd(valor: Any) -> str:
    """`3.456` -> `"3,46"` (como `/gasto`)."""
    v = Decimal(str(valor or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _nombre_lead(lead_id: int) -> str:
    try:
        return Lead.objects.filter(pk=lead_id).values_list("nombre", flat=True).first() or ""
    except Exception:
        return ""


def _panel_url(lead_id: Any) -> str:
    base = str(getattr(settings, "PANEL_BASE_URL", "") or "").rstrip("/")
    return f"{base}/panel/leads/{lead_id}/" if base.startswith("http") else ""


def _enriquecer_un_lead(lead_id: int, usuario: str, forzar: bool) -> dict[str, Any]:
    lock = IG_LOCK_KEY.format(lead_id=lead_id)
    if not cache.add(lock, 1, IG_LOCK_TIMEOUT_S):  # la corrida y un /ig a la vez no pagan dos veces
        return {"lead_id": lead_id, "nombre": _nombre_lead(lead_id), "estado": "en_curso"}
    try:
        return ig_enriquecer.enriquecer(lead_id, usuario=usuario, forzar=forzar).as_dict()
    except BudgetExceeded:
        logger.warning("enriquecer_instagram(%s): sin presupuesto de Apify", lead_id)
        estado = "sin_presupuesto"
    except (InstagramNotConfigured, GoogleSearchNotConfigured):
        logger.warning("enriquecer_instagram(%s): falta APIFY_TOKEN", lead_id)
        estado = "no_configurado"
    except (InstagramError, GoogleSearchError) as exc:  # mensajes propios: sin token ni URLs
        logger.warning("enriquecer_instagram(%s): %s", lead_id, exc)
        estado = "error"
    except Exception:  # incluye SoftTimeLimitExceeded: un lead no frena a los demás
        logger.exception("enriquecer_instagram(%s): error inesperado", lead_id)
        estado = "error"
    finally:
        cache.delete(lock)
    return {"lead_id": lead_id, "nombre": _nombre_lead(lead_id), "estado": estado}


# Por lead: Google (≤ 120 s) + un perfil (≤ 120 s) + 7 imágenes (≤ 15 s c/u) + el chequeo de una web
# nueva (≤ 25 s), dos veces si lo que enlaza la web no sirve: bajo el límite.
@shared_task(name=IG_TASK_NAME, soft_time_limit=600, time_limit=660)
def enriquecer_instagram(
    lead_id: int, usuario: str = "", forzar: bool = False, avisar: bool = False, corrida: str = ""
) -> dict[str, Any]:
    """Instagram automático de un lead (`ig_enriquecer.enriquecer`). Nunca lanza: lo que falla queda
    como `error`, `sin_presupuesto` o `no_configurado`. `corrida`: guarda el resultado para
    `resumen_instagram`; `avisar`: se lo manda a Ulises (lo usa `/ig`, que la encola por nombre)."""
    resultado = _enriquecer_un_lead(lead_id, usuario, forzar)
    if corrida:
        try:
            cache.set(IG_CORRIDA_KEY.format(corrida=corrida, lead_id=lead_id), resultado, IG_CORRIDA_TTL_S)
        except Exception:
            logger.exception("enriquecer_instagram(%s): no se pudo guardar el resultado para el resumen", lead_id)
    if avisar:
        _send(texto_instagram(resultado))
    return resultado


def texto_instagram(r: dict[str, Any]) -> str:
    """El resultado de un lead para Telegram (`/ig`)."""
    lead_id = r.get("lead_id")
    nombre = _md(r.get("nombre") or f"#{lead_id}")
    usuario = _md(r.get("usuario") or "")
    estado = r.get("estado")
    if estado == "confirmado":
        lineas = [f"📸 Instagram de {nombre}: ✅ @{usuario}"]
        if r.get("privada"):
            lineas.append("🔒 Es una cuenta privada: no se ven sus fotos.")
        if r.get("web_nueva"):
            lineas.append(f"🌐 Tenía web en el perfil y quedó como la web del lead: {r['web_nueva']}")
    elif estado == "dudoso":
        lineas = [
            f"📸 Instagram de {nombre}: 🤔 @{usuario}, no estoy seguro de que sea el suyo. "
            f"Miralo en el panel; si no es, /ig {lead_id} @usuario."
        ]
    elif estado == "no_encontrado":
        return f"🤷 No encontré el Instagram de {nombre}. Si lo conocés: /ig {lead_id} @usuario"
    elif estado == "sin_presupuesto":
        return f"💸 Sin presupuesto de Apify este mes: no busqué el Instagram de {nombre}."
    elif estado == "no_configurado":
        return "⚠️ Falta APIFY_TOKEN en .env: no puedo buscar en Instagram."
    elif estado == "en_curso":
        return f"⏳ Ya estoy buscando el Instagram de {nombre}."
    elif estado == "no_existe":
        return f"No existe el lead #{lead_id}."
    else:
        return f"⚠️ No pude buscar el Instagram de {nombre} ahora (mirá los logs). Probá de nuevo en un rato."
    panel = _panel_url(lead_id)
    if panel:
        lineas.append(f"Ver en el panel: {panel}")
    return "\n".join(lineas)


def _gasto_apify_desde(inicio: str) -> dict[str, Any]:
    """Lo que registró Apify desde `inicio` (Maps aparte) y en el mes, contra su tope propio."""
    from core.costs.models import ApiCost

    try:
        filas = list(
            ApiCost.objects.filter(proveedor="apify", fecha__gte=datetime.fromisoformat(inicio)).values_list(
                "concepto", "usd"
            )
        )
        maps = sum((usd for concepto, usd in filas if concepto == "maps_search"), Decimal(0))  # `maps_apify`
        total = sum((usd for _, usd in filas), Decimal(0))
        tope = costs.provider_cap("apify")
        return {
            "usd_corrida": float(total),
            "usd_maps": float(maps),
            "usd_instagram": float(total - maps),
            "usd_mes": float(costs.month_by_provider()["apify"]),
            "usd_tope": float(tope) if tope is not None else None,
        }
    except Exception:
        logger.exception("resumen_instagram: no se pudo calcular el gasto de Apify")
        return {}


def format_resumen_instagram(r: dict[str, Any]) -> str:
    lineas = [f"📸 Instagram de la prospección ({r['leads']} leads)"]
    if r.get("no_configurado"):
        lineas.append(f"⚠️ Falta APIFY_TOKEN en .env: {r['no_configurado']} sin buscar.")
    lineas += [
        f"✅ Confirmados: {r['confirmado']}",
        f"🤔 Dudosos: {r['dudoso']}" + (" (revisalos en el panel)" if r["dudoso"] else ""),
        f"❌ No encontrados: {r['no_encontrado']}",
    ]
    if r.get("errores"):
        lineas.append(f"⚠️ Errores: {r['errores']} (ver logs)")
    if r.get("sin_presupuesto"):
        lineas.append(f"💸 Sin presupuesto: {r['sin_presupuesto']} (quedan para la próxima)")
    if r.get("salteado"):
        lineas.append(f"⏭️ Ya buscados: {r['salteado']}")
    if "usd_corrida" in r:
        linea = (
            f"💵 Apify en esta corrida: USD {_usd(r['usd_corrida'])} "
            f"(Maps {_usd(r['usd_maps'])} + Instagram {_usd(r['usd_instagram'])})"
        )
        if r.get("usd_tope") is not None:
            linea += f" · mes: USD {_usd(r['usd_mes'])} de {_usd(r['usd_tope'])}"
        lineas.append(linea)
    return "\n".join(lineas)


@shared_task(name=IG_RESUMEN_TASK_NAME)
def resumen_instagram(lead_ids: list[int], corrida: str, inicio: str) -> dict[str, Any]:
    """Último eslabón de la cadena: cuenta el resultado de cada lead (uno sin resultado, p. ej. una
    tarea que murió, cuenta como error), suma lo que gastó Apify desde `inicio` (ISO) y avisa."""
    claves = [IG_CORRIDA_KEY.format(corrida=corrida, lead_id=lead_id) for lead_id in lead_ids]
    try:
        guardados = cache.get_many(claves)
    except Exception:
        logger.exception("resumen_instagram: no se pudieron leer los resultados")
        guardados = {}
    conteo = Counter(str((r or {}).get("estado") or "") for r in guardados.values() if isinstance(r, dict))
    resumen: dict[str, Any] = {
        "leads": len(lead_ids),
        "confirmado": conteo["confirmado"],
        "dudoso": conteo["dudoso"],
        "no_encontrado": conteo["no_encontrado"],
        "sin_presupuesto": conteo["sin_presupuesto"],
        "no_configurado": conteo["no_configurado"],
        "salteado": conteo["salteado"] + conteo["en_curso"],
    }
    resumen["errores"] = len(lead_ids) - sum(conteo[e] for e in _IG_CONOCIDOS)
    resumen.update(_gasto_apify_desde(inicio))
    logger.info("resumen_instagram: %s", resumen)
    _send(format_resumen_instagram(resumen))
    return resumen


# --- Dossier de los mejores leads (13.D2) ----------------------------------

DEMOS_TASK = "apps.leads.tasks.dossiers_semanales"
DEMOS_LOCK_KEY = "dossiers_semanales_lock"


@shared_task(name=DEMOS_TASK)
def dossiers_semanales() -> dict[str, Any]:
    """Lunes 06:00: dossier de los `DEMOS_POR_SEMANA` mejores leads (ver `apps.leads.demos`)."""
    from . import demos

    if not getattr(settings, "LEADS_ACTIVO", True):
        return {"skipped": "pausa"}
    if not cache.add(DEMOS_LOCK_KEY, 1, timeout=LOCK_TIMEOUT_S):
        logger.warning("dossiers_semanales: ya hay una corrida en curso")
        return {"skipped": "lock"}
    try:
        return demos.correr_semana()
    finally:
        cache.delete(DEMOS_LOCK_KEY)


PREPARAR_VISITA_TASK = "apps.leads.tasks.preparar_visita"


@shared_task(name=PREPARAR_VISITA_TASK)
def preparar_visita(lead_id: int) -> dict[str, Any]:
    """Botón "Preparar la visita" de la ficha: dossier + plan de abordaje de un lead."""
    from . import demos

    return demos.preparar(lead_id)


CONSEJO_VISITA_TASK = "apps.leads.tasks.consejo_visita"


@shared_task(name=CONSEJO_VISITA_TASK)
def consejo_visita(lead_id: int) -> str:
    """Después de marcar cómo fue una visita: consejo de ventas para la próxima (Haiku)."""
    from . import consejo

    try:
        return consejo.generar(lead_id)
    except Exception:
        logger.exception("consejo_visita: falló el lead %s", lead_id)
        return ""
