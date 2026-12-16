"""Que cada lugar del plan tenga su pieza lista para aprobar (2026-12).

Antes, el lunes se renderizaban solo las 2 ideas más nuevas del banco (`MARKETING_AUTOGENERAR`) y el
plan elegía otras: muchas historias y carruseles del plan nunca se generaban, y un render que fallaba
(guion inválido, repetido, render caído) quedaba `fallido` para siempre.

Ahora:

- `preparar(desde, hasta)` recorre los lugares de carrusel e historia del plan en esas fechas:
  - sin pieza → pide una idea de ese formato (Haiku) y la pone en el lugar;
  - pieza sin render listo → la genera (guion + render);
  - render fallido → reintenta con el error como feedback, hasta `PREPARAR_INTENTOS_DIA` veces por
    pieza y por día (no gasta presupuesto en un loop).
- Corre después del plan del lunes (toda la semana) y todos los días a las 13:00 y 18:00 para hoy,
  mañana y pasado (así a la noche está todo lo de mañana para aprobar).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from apps.estudio.models import PiezaContenido

from . import pipeline
from .models import GuionReel, RenderPieza, SlotPublicacion

log = logging.getLogger(__name__)

R = RenderPieza.Estado
FORMATOS = ("carrusel", "historia", "reel")  # reel = animado con voz; los hablados (con guion) los graba Ulises
EN_CURSO = (R.PENDIENTE, R.RENDERIZANDO)
SIRVE = (R.LISTO, R.APROBADO)


def _intentos_max() -> int:
    return int(getattr(settings, "PREPARAR_INTENTOS_DIA", 3))


@dataclass
class Resultado:
    listas: list[int] = field(default_factory=list)  # ids de RenderPieza listos
    fallidas: list[str] = field(default_factory=list)  # "idea: motivo"
    ideas_nuevas: list[int] = field(default_factory=list)
    sin_pieza: int = 0


def _fallidos_hoy(pieza: PiezaContenido) -> int:
    inicio = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    return RenderPieza.objects.filter(pieza=pieza, estado=R.FALLIDO, creado__gte=inicio).count()


def _idea_para(slot: SlotPublicacion) -> PiezaContenido | None:
    """Una pieza del banco del formato del lugar (sin fecha) o, si no hay, una idea nueva de Haiku."""
    from .plan import _pieza_para

    usadas = set(
        SlotPublicacion.objects.filter(semana=slot.semana, pieza__isnull=False).values_list("pieza_id", flat=True)
    )
    pieza = _pieza_para(slot.formato, usadas)
    if pieza is None:
        pieza = _idea_nueva(slot.formato)
    if pieza is None:
        return None
    slot.pieza = pieza
    slot.pilar = slot.pilar or pieza.pilar
    slot.save(update_fields=["pieza", "pilar"])
    PiezaContenido.objects.filter(pk=pieza.pk).update(fecha=slot.fecha, hora=slot.hora)
    pieza.refresh_from_db()
    return pieza


def _idea_nueva(formato: str) -> PiezaContenido | None:
    """Pide ideas a Haiku y se queda con la primera de `formato` (si ninguna lo es, adapta la primera)."""
    from core.contracts import BudgetExceeded, registry
    from core.contracts.ideas import validar_idea

    from . import estrategia

    ctx = pipeline.contexto_ideas(3)
    ctx["formato_obligatorio"] = formato
    try:
        propuestas = registry.get_llm_client().proponer_ideas(ctx, cantidad=3)
    except BudgetExceeded:
        log.warning("preparar: sin presupuesto para pedir una idea de %s", formato)
        return None
    except Exception:
        log.exception("preparar: falló la idea nueva de %s", formato)
        return None
    validas = [i for i in propuestas.ideas if not validar_idea(i)]
    aceptadas, _ = estrategia.filtrar_ideas(validas, len(validas))
    if not aceptadas:
        return None
    idea = next((i for i in aceptadas if i["formato"] == formato), aceptadas[0])
    return PiezaContenido.objects.create(
        idea=idea["idea"], estado=PiezaContenido.Estado.IDEA, semana=PiezaContenido.Semana.BANCO,
        pilar=idea["pilar"], formato=formato, objetivo=idea["objetivo"], tema=idea["tema"],
        texto=f"Por qué: {idea['por_que']}",
    )


def preparar_pieza(pieza: PiezaContenido, res: Resultado) -> None:
    pipeline.liberar_trabados(pieza)
    renders = RenderPieza.objects.filter(pieza=pieza)
    if renders.filter(estado__in=SIRVE + EN_CURSO).exists():
        return
    if _fallidos_hoy(pieza) >= _intentos_max():
        ultimo = renders.filter(estado=R.FALLIDO).order_by("-version").first()
        res.fallidas.append(f"{pieza.idea}: {ultimo.error if ultimo else 'falló'}")
        return
    render = pipeline.generar(pieza.pk)
    if render is None:
        return
    if render.estado == R.LISTO:
        res.listas.append(render.pk)
    else:
        res.fallidas.append(f"{pieza.idea}: {render.error}")


def reel_desde_guion(slot: SlotPublicacion) -> PiezaContenido:
    """Ulises no grabó el reel hablado de este lugar: arma una pieza de reel animado con el mismo
    contenido (el guion hablado va de base para Sonnet) y la deja en el lugar. El render lo encola quien
    llama (`tasks.generar_pieza`); si falla, `preparar` lo reintenta."""
    if slot.formato != "reel" or slot.guion_id is None:
        raise ValueError("ese lugar no es un reel hablado")
    if slot.pieza_id:
        return slot.pieza
    g: GuionReel = slot.guion
    texto = (
        "Base: el guion de un reel hablado que Ulises no llegó a grabar. Convertilo en un reel animado con "
        "voz en off que cuente lo mismo (mismo gancho, mismas ideas y mismo cierre), adaptado a escenas.\n\n"
        f"Gancho: {g.gancho}\n\n{g.guion}"
    )[:6000]
    pieza = PiezaContenido.objects.create(
        idea=g.titulo[:300], estado=PiezaContenido.Estado.BORRADOR, formato="reel",
        pilar=slot.pilar if slot.pilar in PiezaContenido.Pilar.values else "",
        fecha=slot.fecha, hora=slot.hora, texto=texto,
    )
    slot.pieza = pieza
    slot.save(update_fields=["pieza"])
    return pieza


def preparar(desde: date | None = None, hasta: date | None = None) -> Resultado:
    """Deja lista (para aprobar) la pieza de cada lugar de carrusel, historia o reel animado entre `desde` y `hasta`."""
    res = Resultado()
    if not settings.MARKETING_ACTIVO:
        return res
    desde = desde or timezone.localdate()
    hasta = hasta or desde + timedelta(days=2)
    slots = SlotPublicacion.objects.filter(
        fecha__gte=desde, fecha__lte=hasta, formato__in=FORMATOS,
        estado__in=(SlotPublicacion.Estado.SUGERIDO, SlotPublicacion.Estado.LISTO),
    ).filter(
        # Un reel hablado con guion lo graba Ulises; sin guion, Jarvis lo hace animado. Si Ulises tocó
        # "Generar" (reel_desde_guion), el lugar ya tiene pieza y se reintenta como cualquier otra.
        Q(guion__isnull=True) | Q(pieza__isnull=False),
    ).select_related("pieza").order_by("fecha", "hora")
    for slot in slots:
        pieza = slot.pieza
        if pieza is not None and pieza.estado == PiezaContenido.Estado.PUBLICADO:
            continue
        if pieza is None:
            pieza = _idea_para(slot)
            if pieza is None:
                res.sin_pieza += 1
                continue
            if pieza.renders.count() == 0:
                res.ideas_nuevas.append(pieza.pk)
        try:
            preparar_pieza(pieza, res)
        except Exception:  # una pieza rota no frena a las demás
            log.exception("preparar: falló la pieza %s", pieza.pk)
            res.fallidas.append(f"{pieza.idea}: error inesperado")
    if res.fallidas:
        pipeline._avisar(
            "⚠️ Piezas del plan que no pude dejar listas (reintento más tarde):\n"
            + "\n".join(f"• {pipeline.esc(f, 200)}" for f in res.fallidas[:6])
        )
    return res
