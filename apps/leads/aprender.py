"""Jarvis aprende de los descartes de Ulises (2026-12).

Ulises no quiere revisar los mismos errores todas las semanas. Cada vez que descarta un lead desde
el panel (con un motivo rápido) o marca que una visita "no le interesa", eso queda como señal en
contra de ese *tipo* de lead: su rubro, su localidad y su tamaño (por cantidad de reseñas). Lo que
terminó en reunión o cliente cuenta a favor.

1. **Bloqueo inmediato** de lo puntual: un lead descartado no vuelve (ya pasaba: el upsert por
   `place_id` conserva el estado).
2. **Patrones** (`detectar`): si un tipo junta `MINIMOS[campo]` descartes en `VENTANA_DIAS` días y
   casi nunca funcionó (localidad y tamaño solo cuentan descartes por "Muy lejos" / "Muy chico"; al menos `PROPORCION` de las señales en contra), nace una `ReglaLead`
   *propuesta*. No cambia nada sola: aparece en la bandeja del inicio para que Ulises elija.
3. **Reglas confirmadas** (`decidir`):
   - `bajar`: el puntaje de esos leads baja `ajuste` puntos (sobre el de la IA, `score_ia`), los que
     ya están y los que vengan (`puntaje_final`, desde `repository.save_score`).
   - `bloquear`: además se pausan las búsquedas de ese rubro o localidad (menos gasto de Apify), se
     descartan los que estaban sin tocar (nuevo/sugerido) y los nuevos que aparezcan nacen
     descartados (`al_crear`), así no gastan Haiku ni Apify en Instagram.
   - `rechazada`: sigue igual. Si después los descartes se duplican, se vuelve a proponer.
   Todo se puede deshacer desde Leads → "Lo que aprendió".

Sin IA y sin gasto: son cuentas sobre la base.
"""

from __future__ import annotations

from collections import Counter
from datetime import timedelta
from typing import Any

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from core.contracts import types as ct

from .models import Interaction, Lead, ReglaLead, SearchTarget

S = ct.LeadStatus
R = ReglaLead.Estado

VENTANA_DIAS = 180
MINIMOS = {"rubro": 3, "localidad": 3, "tamano": 3}
# Localidad y tamaño solo aprenden de los descartes cuyo motivo habla de eso ("Muy lejos", "Muy chico"):
# si no, la localidad donde más se prospecta juntaría descartes de cualquier otra cosa. Esos descartes
# tampoco cuentan contra el rubro.
MOTIVOS_DE = {"localidad": ("lejos",), "tamano": ("chico", "chiquito")}
PROPORCION = 0.8  # señales en contra sobre el total (en contra + a favor)
AJUSTE = -25
ORIGEN = "aprendizaje"

# Motivos rápidos del botón "Descartar" (igual se puede escribir otro).
MOTIVOS_DESCARTE = (
    "Rubro que no me sirve",
    "Muy chico",
    "Muy lejos",
    "Ya tiene quien le haga",
    "Cadena o franquicia",
    "Los datos están mal",
)

# Estados en los que Ulises todavía no hizo nada con el lead: una regla los puede tocar.
ABIERTOS = (S.NUEVO.value, S.SUGERIDO.value, S.CONTACTAR.value, S.MAS_TARDE.value)
SIN_TOCAR = (S.NUEVO.value, S.SUGERIDO.value)

TAMANOS = {
    "chico": ("chico (menos de 15 reseñas)", 0, 14),
    "mediano": ("mediano (15 a 99 reseñas)", 15, 99),
    "grande": ("grande (100 reseñas o más)", 100, None),
}


def tamano(lead: Lead) -> str:
    n = lead.user_rating_count
    if n is None:
        return ""
    for clave, (_, lo, hi) in TAMANOS.items():
        if n >= lo and (hi is None or n <= hi):
            return clave
    return ""


def valor_de(lead: Lead, campo: str) -> str:
    return tamano(lead) if campo == "tamano" else (getattr(lead, campo, "") or "")


def describir(regla: ReglaLead) -> str:
    """"los leads de rubro peluquería", "los comercios chicos (menos de 15 reseñas)"."""
    if regla.campo == "tamano":
        return f"los comercios {TAMANOS.get(regla.valor, (regla.valor,))[0]}"
    if regla.campo == "localidad":
        return f"los leads de {regla.valor}"
    return f"los leads de rubro {regla.valor}"


def _filtro(campo: str, valor: str) -> Q:
    if campo == "tamano":
        _, lo, hi = TAMANOS[valor]
        q = Q(user_rating_count__gte=lo)
        return q & Q(user_rating_count__lte=hi) if hi is not None else q
    return Q(**{campo: valor})


# --- 1. Señales ----------------------------------------------------------------------------------


def descartar(lead: Lead, motivo: str = "", origen: str = "panel") -> Lead:
    """Ulises descarta el lead: queda el motivo (alimenta los patrones) y el historial."""
    motivo = (motivo or "").strip()[:300]
    with transaction.atomic():
        anterior = lead.status
        lead.status = S.DESCARTADO.value
        lead.descarte_motivo, lead.descartado_en = motivo, timezone.now()
        lead.next_action_at = None
        lead.save(update_fields=["status", "descarte_motivo", "descartado_en", "next_action_at", "updated_at"])
        Interaction.objects.create(
            lead=lead, kind=ct.InteractionKind.ESTADO.value,
            text="Descartado" + (f": {motivo}" if motivo else ""),
            extra={"origen": origen, "de": anterior, "a": lead.status, "motivo": motivo},
        )
    return lead


def _senales(desde) -> tuple[list[Lead], list[Lead]]:
    """(en contra, a favor) de los últimos `VENTANA_DIAS`."""
    en_contra = list(Lead.objects.filter(
        Q(descartado_en__gte=desde, status=S.DESCARTADO.value) | Q(resultado="no_interesa", resultado_en__gte=desde)
    ))
    a_favor = list(Lead.objects.filter(
        Q(resultado__in=("interesado", "cerro")) | Q(status__in=(S.REUNION.value, S.CLIENTE.value)),
        updated_at__gte=desde,
    ))
    return en_contra, a_favor


def _motivo(lead: Lead) -> str:
    return lead.descarte_motivo if lead.descartado_en else lead.resultado_motivo


def _cuenta_para(lead: Lead, campo: str) -> bool:
    motivo = _motivo(lead).lower()
    habla_de = {c for c, claves in MOTIVOS_DE.items() if any(k in motivo for k in claves)}
    return campo in habla_de if campo in MOTIVOS_DE else not habla_de


# --- 2. Patrones -----------------------------------------------------------------------------------


def detectar(ahora=None) -> list[ReglaLead]:
    """Propone reglas nuevas para los tipos de lead que se descartan seguido. Devuelve las nuevas."""
    ahora = ahora or timezone.now()
    en_contra, a_favor = _senales(ahora - timedelta(days=VENTANA_DIAS))
    nuevas: list[ReglaLead] = []
    for campo, minimo in MINIMOS.items():
        senales = [l for l in en_contra if _cuenta_para(l, campo)]
        contra = Counter(v for l in senales if (v := valor_de(l, campo)))
        favor = Counter(v for l in a_favor if (v := valor_de(l, campo)))
        for valor, neg in contra.items():
            pos = favor.get(valor, 0)
            if neg < minimo or neg / (neg + pos) < PROPORCION:
                continue
            motivos = Counter(m for l in senales if valor_de(l, campo) == valor and (m := _motivo(l)))
            top = [m for m, _ in motivos.most_common(3)]
            regla = ReglaLead.objects.filter(campo=campo, valor=valor).first()
            if regla is None:
                regla = ReglaLead.objects.create(campo=campo, valor=valor[:120], negativos=neg, positivos=pos,
                                                 motivos=top, ajuste=AJUSTE)
                nuevas.append(regla)
                continue
            if regla.estado == R.RECHAZADA and neg >= 2 * int((regla.extra or {}).get("negativos_al_rechazar", neg)):
                regla.estado, regla.decidida_en = R.PROPUESTA, None
                nuevas.append(regla)
            regla.negativos, regla.positivos, regla.motivos = neg, pos, top
            regla.save()
    return nuevas


# --- 3. Aplicar ------------------------------------------------------------------------------------


def _reglas_activas() -> list[ReglaLead]:
    return list(ReglaLead.objects.filter(estado__in=(R.BAJAR, R.BLOQUEAR)))


def _aplican(lead: Lead, reglas: list[ReglaLead]) -> list[ReglaLead]:
    return [r for r in reglas if valor_de(lead, r.campo) == r.valor]


def puntaje_final(lead: Lead, reglas: list[ReglaLead] | None = None) -> tuple[int | None, list[ReglaLead]]:
    """Puntaje de la IA más los ajustes de las reglas confirmadas (entre 0 y 100)."""
    base = lead.score_ia if lead.score_ia is not None else lead.score
    if base is None:
        return None, []
    aplican = _aplican(lead, _reglas_activas() if reglas is None else reglas)
    return max(0, min(100, base + sum(r.ajuste for r in aplican))), aplican


def nota_ajuste(aplican: list[ReglaLead]) -> str:
    return "; ".join(f"{r.ajuste:+d} porque descartás seguido {describir(r)}" for r in aplican)


def recalcular(qs) -> int:
    """Rehace el puntaje de los leads de `qs` con las reglas de ahora. Devuelve cuántos cambiaron."""
    reglas = _reglas_activas()
    cambiados = 0
    for lead in qs.filter(Q(score__isnull=False) | Q(score_ia__isnull=False)):
        if lead.score_ia is None:
            lead.score_ia = lead.score
        nuevo, _ = puntaje_final(lead, reglas)
        if nuevo != lead.score:
            cambiados += 1
        lead.score = nuevo
        lead.save(update_fields=["score", "score_ia", "updated_at"])
    return cambiados


def bloqueo_para(lead: Lead) -> ReglaLead | None:
    return next(iter(_aplican(lead, list(ReglaLead.objects.filter(estado=R.BLOQUEAR)))), None)


def al_crear(lead: Lead) -> None:
    """Lead recién traído (sin guardar): si una regla dice "no buscar más", nace descartado."""
    regla = bloqueo_para(lead)
    if regla is not None:
        lead.status = S.DESCARTADO.value
        lead._regla_bloqueo = regla  # para dejar el historial después del save


def despues_de_crear(lead: Lead) -> None:
    regla = getattr(lead, "_regla_bloqueo", None)
    if regla is not None:
        Interaction.objects.create(
            lead=lead, kind=ct.InteractionKind.ESTADO.value,
            text=f"Descartado solo: le dijiste a Jarvis que no busque más {describir(regla)}.",
            extra={"origen": ORIGEN, "regla": regla.pk, "accion": "descartado_solo"},
        )


def _pausar_busquedas(regla: ReglaLead) -> list[int]:
    if regla.campo not in ("rubro", "localidad"):
        return []
    qs = SearchTarget.objects.filter(activo=True, **{regla.campo: regla.valor})
    ids = list(qs.values_list("id", flat=True))
    qs.update(activo=False)
    return ids


def decidir(regla: ReglaLead, estado: str) -> dict[str, int]:
    """Ulises elige qué hacer con la regla. Devuelve qué cambió (para el mensaje del panel)."""
    if estado not in (R.BAJAR, R.BLOQUEAR, R.RECHAZADA):
        raise ValueError("Opción inválida")
    out = {"puntajes": 0, "descartados": 0, "busquedas_pausadas": 0, "busquedas_reactivadas": 0}
    with transaction.atomic():
        anterior = regla.estado
        extra = dict(regla.extra or {})
        if anterior == R.BLOQUEAR and estado != R.BLOQUEAR and extra.get("busquedas_pausadas"):
            out["busquedas_reactivadas"] = SearchTarget.objects.filter(id__in=extra.pop("busquedas_pausadas")).update(activo=True)
        if estado == R.RECHAZADA:
            extra["negativos_al_rechazar"] = regla.negativos
        regla.estado, regla.decidida_en, regla.extra = estado, timezone.now(), extra
        regla.save()
        afectados = Lead.objects.filter(_filtro(regla.campo, regla.valor), status__in=ABIERTOS)
        out["puntajes"] = recalcular(afectados)
        if estado == R.BLOQUEAR:
            for lead in afectados.filter(status__in=SIN_TOCAR):
                anterior_lead = lead.status
                lead.status = S.DESCARTADO.value
                lead.save(update_fields=["status", "updated_at"])
                Interaction.objects.create(
                    lead=lead, kind=ct.InteractionKind.ESTADO.value,
                    text=f"Descartado solo: le dijiste a Jarvis que no busque más {describir(regla)}.",
                    extra={"origen": ORIGEN, "regla": regla.pk, "accion": "descartado_solo", "de": anterior_lead},
                )
                out["descartados"] += 1
            pausadas = _pausar_busquedas(regla)
            regla.extra = {**regla.extra, "busquedas_pausadas": [*regla.extra.get("busquedas_pausadas", []), *pausadas]}
            regla.save(update_fields=["extra"])
            out["busquedas_pausadas"] = len(pausadas)
    return out


def mensaje_decision(regla: ReglaLead, out: dict[str, int]) -> str:
    if regla.estado == R.RECHAZADA:
        txt = f"Listo, sigo igual con {describir(regla)}."
        if out["puntajes"]:
            txt += f" Volví {out['puntajes']} puntaje{'s' if out['puntajes'] > 1 else ''} a como estaban."
        return txt
    partes = []
    if out["puntajes"]:
        partes.append(f"bajé el puntaje de {out['puntajes']}")
    if out["descartados"]:
        partes.append(f"descarté {out['descartados']} que estaban sin tocar")
    if out["busquedas_pausadas"]:
        partes.append(f"pausé {out['busquedas_pausadas']} búsqueda{'s' if out['busquedas_pausadas'] > 1 else ''}")
    accion = "no busco más" if regla.estado == R.BLOQUEAR else "les bajo el puntaje a"
    txt = f"Aprendido: {accion} {describir(regla)}."
    return txt + (" Ya " + ", ".join(partes) + "." if partes else "")


# --- 4. Resumen para el panel ----------------------------------------------------------------------


def resumen(dias: int = 7) -> dict[str, Any]:
    desde = timezone.now() - timedelta(days=dias)
    reglas = list(ReglaLead.objects.all())
    activas = [r for r in reglas if r.activa]
    abiertos = Lead.objects.filter(status__in=ABIERTOS, score_ia__isnull=False)
    return {
        "propuestas": [r for r in reglas if r.estado == R.PROPUESTA],
        "activas": activas,
        "rechazadas": [r for r in reglas if r.estado == R.RECHAZADA],
        "descartados_solos": Interaction.objects.filter(
            extra__origen=ORIGEN, extra__accion="descartado_solo", created_at__gte=desde).count(),
        "ajustados": sum(1 for l in abiertos if l.score is not None and l.score != l.score_ia),
        "descartes_tuyos": Lead.objects.filter(descartado_en__gte=desde).count(),
        "busquedas_pausadas": sum(len((r.extra or {}).get("busquedas_pausadas", [])) for r in activas),
        "dias": dias,
    }
