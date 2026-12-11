"""Resultado de la visita a un lead y lo que se aprende de eso (2026-12).

Ulises vende en persona: después de pasar por un comercio toca un botón en la ficha
(o en la ruta del día) y Jarvis anota cómo le fue. Eso:

- mueve el lead de estado (le interesó → reunión, cerró → cliente, no le interesa → descartado,
  no estaba → queda en "a contactar" para la próxima vuelta);
- queda en el historial como contacto, con el motivo;
- alimenta `aprendizaje()`: qué rubros, servicios y rangos de puntaje terminan en algo, y por qué
  dicen que no. Así se ve si el puntaje de Jarvis acierta.

Nada sale hacia el comercio: es solo registro.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from django.db import transaction
from django.utils import timezone

from core.contracts import types as ct

from .models import Interaction, Lead

S = ct.LeadStatus

RESULTADOS: dict[str, dict[str, Any]] = {
    "no_estaba": {"label": "No estaba / cerrado", "estado": S.CONTACTAR.value, "cuenta_visita": False},
    "no_interesa": {"label": "No le interesa", "estado": S.DESCARTADO.value, "cuenta_visita": True},
    "interesado": {"label": "Le interesó", "estado": S.REUNION.value, "cuenta_visita": True},
    "cerro": {"label": "Cerró", "estado": S.CLIENTE.value, "cuenta_visita": True},
}

# Motivos rápidos para "no le interesa" (igual se puede escribir otro).
MOTIVOS_NO = ("Ya tiene quien le haga", "Muy caro", "No lo necesita", "No es el momento", "No decide él/ella")


def registrar(lead: Lead, resultado: str, motivo: str = "", que_paso: str = "") -> Lead:
    """`que_paso`: lo que Ulises escribe de la visita (opcional); con eso Jarvis le arma un
    consejo para la próxima (`apps.leads.consejo`)."""
    if resultado not in RESULTADOS:
        raise ValueError("resultado inválido")
    info = RESULTADOS[resultado]
    motivo = (motivo or "").strip()[:300]
    que_paso = (que_paso or "").strip()[:1500]
    with transaction.atomic():
        anterior = lead.status
        lead.resultado, lead.resultado_motivo, lead.resultado_en = resultado, motivo, timezone.now()
        lead.status = info["estado"]
        lead.save(update_fields=["resultado", "resultado_motivo", "resultado_en", "status", "updated_at"])
        texto = f"Visita: {info['label']}" + (f" ({motivo})" if motivo else "") + (f"\n{que_paso}" if que_paso else "")
        extra = {"origen": "panel", "resultado": resultado, "de": anterior, "a": lead.status}
        if que_paso:
            extra["que_paso"] = que_paso
        Interaction.objects.create(lead=lead, kind=ct.InteractionKind.CONTACTO.value, text=texto, extra=extra)
        from . import consejo

        if consejo.corresponde(resultado, que_paso):
            consejo.pedir(lead)
    return lead


def _rango(score: int | None) -> str:
    if score is None:
        return "sin puntaje"
    if score >= 80:
        return "80 o más"
    if score >= 60:
        return "60 a 79"
    return "menos de 60"


def aprendizaje(minimo: int = 1) -> dict[str, Any]:
    """Tasas de interés (le interesó + cerró sobre visitas reales) por rubro, servicio y puntaje."""
    visitados = [l for l in Lead.objects.exclude(resultado="").only(
        "resultado", "resultado_motivo", "rubro", "servicio_sugerido", "score") if RESULTADOS.get(l.resultado, {}).get("cuenta_visita")]

    def tabla(clave) -> list[dict[str, Any]]:
        grupos: dict[str, list[Lead]] = defaultdict(list)
        for l in visitados:
            grupos[clave(l) or "—"].append(l)
        filas = []
        for nombre, ls in grupos.items():
            if len(ls) < minimo:
                continue
            si = sum(1 for l in ls if l.resultado in ("interesado", "cerro"))
            filas.append({"nombre": nombre, "visitas": len(ls), "interes": si,
                          "cerrados": sum(1 for l in ls if l.resultado == "cerro"),
                          "tasa": round(si * 100 / len(ls))})
        return sorted(filas, key=lambda f: (-f["tasa"], -f["visitas"]))

    servicios = dict((s.value, s.value.replace("_", " ").capitalize()) for s in ct.ServiceKind)
    motivos = Counter(l.resultado_motivo for l in visitados if l.resultado == "no_interesa" and l.resultado_motivo)
    total = len(visitados)
    interes = sum(1 for l in visitados if l.resultado in ("interesado", "cerro"))
    return {
        "visitas": total,
        "interes": interes,
        "cerrados": sum(1 for l in visitados if l.resultado == "cerro"),
        "tasa": round(interes * 100 / total) if total else 0,
        "por_rubro": tabla(lambda l: l.rubro)[:8],
        "por_servicio": tabla(lambda l: servicios.get(l.servicio_sugerido or "", "")),
        "por_puntaje": tabla(lambda l: _rango(l.score)),
        "motivos_no": motivos.most_common(5),
    }


# --- Ruta de visitas ------------------------------------------------------------------------------

ESTADOS_RUTA = (S.CONTACTAR.value, S.SUGERIDO.value)
MAX_PARADAS = 10  # Maps acepta 9 paradas intermedias + destino (en el navegador del celu, solo 3)


def _parada(lead: Lead) -> str:
    return ", ".join(x for x in (lead.nombre, lead.direccion, lead.localidad) if x)


def localidades() -> list[tuple[str, int]]:
    cuenta = Counter(Lead.objects.filter(status__in=ESTADOS_RUTA).exclude(localidad="")
                     .values_list("localidad", flat=True))
    return cuenta.most_common()


def ruta(localidad: str) -> dict[str, Any]:
    """Los mejores leads para visitar en `localidad` (primero los que decidiste contactar) y el link
    de Google Maps con todas las paradas, saliendo de donde estés."""
    from urllib.parse import urlencode

    qs = Lead.objects.filter(status__in=ESTADOS_RUTA, localidad=localidad)
    paradas = sorted(qs, key=lambda l: (l.status != S.CONTACTAR.value, -(l.score or 0)))[:MAX_PARADAS]
    link = ""
    if paradas:
        destino, intermedias = paradas[-1], paradas[:-1]
        params = {"api": "1", "destination": _parada(destino), "travelmode": "driving"}
        if destino.place_id:
            params["destination_place_id"] = destino.place_id
        if intermedias:
            params["waypoints"] = "|".join(_parada(l) for l in intermedias)
            if all(l.place_id for l in intermedias):
                params["waypoint_place_ids"] = "|".join(l.place_id for l in intermedias)
        link = "https://www.google.com/maps/dir/?" + urlencode(params)
    return {"localidad": localidad, "paradas": paradas, "link": link}
