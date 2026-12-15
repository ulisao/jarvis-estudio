"""Plan semanal de publicación (2026-12): qué sale cada día, a qué hora y en qué formato.

`generar_plan()` corre el lunes a las 08:50 (después de los guiones y las piezas):

- **Cuántas**: `PLAN_FEED_POR_SEMANA` publicaciones de feed (reels + carruseles) y
  `PLAN_HISTORIAS_POR_SEMANA` historias. De las de feed, `PLAN_REELS_POR_SEMANA` son reels (los
  hablados, con los guiones de la semana); si tus reels rinden bastante más o menos que los
  carruseles (alcance y envíos de `PublicacionIG`), se suma o se resta uno.
- **Qué días y horas**: los de mejor puntaje de `calendario` (tus métricas, la competencia y un
  punto de partida), sin dos posts de feed en días seguidos si se puede evitar. Los reels van a los
  mejores lugares (son los que llegan a gente nueva); los carruseles, a los que siguen.
- **Historias**: en días sin feed, para no desaparecer. Los días que quedan libres son
  descanso y el plan dice por qué.
- **Qué pieza**: el reel lleva su guion; carruseles e historias, la pieza más nueva del banco de ese
  formato (con render si hay). A la pieza se le pone la fecha y la hora del lugar: cuando aprobás el
  render pasa a programada y la publicación del día te la manda a Telegram a esa hora.

`recordatorio_del_dia()` (09:00) avisa qué toca hoy y `marcar_publicados()` (con las métricas de
las 05:10) marca como publicado lo que Instagram muestra que salió.
"""

from __future__ import annotations

import logging
import statistics
from datetime import date, datetime, timedelta
from typing import Any

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from apps.estudio.models import PiezaContenido

from . import calendario, radar, tendencias
from .models import GuionReel, PublicacionIG, RenderPieza, SlotPublicacion

log = logging.getLogger(__name__)

F = SlotPublicacion.Formato
E = SlotPublicacion.Estado
TELEGRAM_MAX = 3800


def _cfg(nombre: str, default: int) -> int:
    return int(getattr(settings, nombre, default))


def semana_a_planificar(hoy: date | None = None) -> date:
    """El lunes de esta semana; el sábado y el domingo ya se planifica la que viene."""
    hoy = hoy or timezone.localdate()
    return radar.lunes(hoy) + (timedelta(days=7) if hoy.weekday() >= 5 else timedelta(0))


# --- cuántos reels ---------------------------------------------------------------------------------


def _tasa(p: PublicacionIG) -> float | None:
    if not p.alcance:
        return None
    return ((p.compartidos or 0) * 2 + (p.guardados or 0)) / p.alcance


def reels_vs_feed() -> float | None:
    """Rendimiento de tus reels dividido el de tu feed (envíos y guardados por alcance), o None sin datos."""
    desde = timezone.now() - timedelta(days=90)
    reels, feed = [], []
    for p in PublicacionIG.objects.filter(fecha__gte=desde):
        t = _tasa(p)
        if t is None:
            continue
        (reels if (p.producto or "").upper() == "REELS" else feed).append(t)
    if len(reels) < 3 or len(feed) < 3:
        return None
    base = statistics.mean(feed)
    return round(statistics.mean(reels) / base, 2) if base else None


def cantidades() -> dict[str, Any]:
    feed = max(_cfg("PLAN_FEED_POR_SEMANA", 4), 0)
    reels = min(max(_cfg("PLAN_REELS_POR_SEMANA", 2), 0), feed)
    relacion = reels_vs_feed()
    motivo = "sin datos propios todavía: reparto de partida"
    if relacion is not None and relacion >= 1.3 and reels < feed:
        reels += 1
        motivo = f"tus reels rinden {relacion:.1f} veces lo que el feed: uno más"
    elif relacion is not None and relacion <= 0.7 and reels > 1:
        reels -= 1
        motivo = f"tus reels rinden {relacion:.1f} veces lo que el feed: uno menos"
    elif relacion is not None:
        motivo = f"reels y feed rinden parecido ({relacion:.1f})"
    animados = min(max(_cfg("PLAN_REELS_ANIMADOS_POR_SEMANA", 2), 0), reels)
    return {"feed": feed, "reels": reels, "animados": animados, "hablados": reels - animados, "carruseles": feed - reels,
            "historias": max(_cfg("PLAN_HISTORIAS_POR_SEMANA", 3), 0), "motivo": motivo}


# --- días y horas ----------------------------------------------------------------------------------


def _disponibles(semana: date, ahora: datetime) -> list[tuple[int, date]]:
    """Días de la semana que todavía se pueden usar (hoy cuenta si queda alguna franja por delante)."""
    out = []
    for d in range(7):
        fecha = semana + timedelta(days=d)
        if fecha < ahora.date():
            continue
        out.append((d, fecha))
    return out


def _franja_libre(dia: int, fecha: date, ahora: datetime, tabla: dict, evitar: set[int] = frozenset()) -> tuple[int, dict] | None:
    opciones = [
        (f, tabla[(dia, f)]) for f in calendario.FRANJAS
        if f not in evitar and (fecha > ahora.date() or f > ahora.hour + 1)
    ]
    return max(opciones, key=lambda x: x[1]["puntaje"]) if opciones else None


PENALIDAD_SEGUIDOS = 0.15  # cuánto puntaje se resigna por cada par de días de feed seguidos


def _elegir_dias_feed(candidatos: list[tuple[int, date, float]], n: int) -> list[tuple[int, date, float]]:
    """Los `n` días que suman más puntaje, restando `PENALIDAD_SEGUIDOS` por cada par de días
    seguidos (la gente se cansa y un post le roba alcance al otro). Son como mucho 7 días: se
    prueban todas las combinaciones."""
    from itertools import combinations

    n = min(n, len(candidatos))
    if n <= 0:
        return []

    def valor(combo):
        dias = sorted(c[0] for c in combo)
        seguidos = sum(1 for a, b in zip(dias, dias[1:]) if b - a == 1)
        return sum(c[2] for c in combo) - PENALIDAD_SEGUIDOS * seguidos

    return list(max(combinations(candidatos, n), key=valor))


# --- piezas ----------------------------------------------------------------------------------------


def _pieza_para(formato: str, usadas: set[int]) -> PiezaContenido | None:
    base = PiezaContenido.objects.filter(
        formato=formato,
        estado__in=(PiezaContenido.Estado.IDEA, PiezaContenido.Estado.BORRADOR),
    ).exclude(pk__in=usadas).filter(Q(fecha__isnull=True) | Q(fecha__gte=timezone.localdate()))
    con_render = base.filter(renders__estado__in=(RenderPieza.Estado.LISTO, RenderPieza.Estado.APROBADO)).distinct()
    return con_render.order_by("-id").first() or base.filter(semana=PiezaContenido.Semana.BANCO).order_by("-id").first()


def _guiones(semana: date) -> list[GuionReel]:
    """Los guiones más recientes que todavía no están en un lugar del plan (de esta semana o la anterior)."""
    return list(
        GuionReel.objects.filter(semana__gte=semana - timedelta(days=7), semana__lte=semana)
        .exclude(slots__semana=semana).order_by("-semana", "numero")
    )


# --- plan ------------------------------------------------------------------------------------------


def generar_plan(semana: date | None = None, *, avisar: bool = True) -> list[SlotPublicacion]:
    """Arma (o rehace) el plan de la semana. Los lugares ya publicados o salteados no se tocan."""
    semana = semana or semana_a_planificar()
    ahora = timezone.localtime()
    tabla = calendario.puntajes()
    cant = cantidades()

    SlotPublicacion.objects.filter(semana=semana, estado=E.SUGERIDO).delete()
    fijos = list(SlotPublicacion.objects.filter(semana=semana))
    dias_ocupados = {s.fecha for s in fijos}

    candidatos = []
    for d, fecha in _disponibles(semana, ahora):
        if fecha in dias_ocupados:
            continue
        libre = _franja_libre(d, fecha, ahora, tabla)
        if libre:
            candidatos.append((d, fecha, libre[1]["puntaje"]))
    feed_n = max(cant["feed"] - sum(1 for s in fijos if s.formato != F.HISTORIA), 0)
    dias_feed = _elegir_dias_feed(candidatos, feed_n)
    dias_feed.sort(key=lambda c: -c[2])  # los mejores primero: ahí van los reels

    nuevos: list[SlotPublicacion] = []
    usadas: set[int] = set()
    guiones = _guiones(semana)
    reels_n = cant["reels"]
    animados_n = min(cant["animados"], reels_n)
    for i, (d, fecha, _) in enumerate(dias_feed):
        franja, info = _franja_libre(d, fecha, ahora, tabla)
        es_reel = i < reels_n
        motivo_hora = f"{calendario.DIAS[d]} {franja:02d} h: puntaje {info['puntaje']:.2f} ({info['fuente']})"
        slot = SlotPublicacion(semana=semana, fecha=fecha, hora=calendario.hora(franja))
        if es_reel and i < animados_n:
            # Reel animado con voz: lo genera Jarvis (preparar.py) como cualquier pieza.
            slot.formato = F.REEL
            slot.pieza = _pieza_para("reel", usadas)
            slot.pilar = slot.pieza.pilar if slot.pieza else "educacion"
            slot.motivo = f"Reel animado con voz (lo arma Jarvis). {motivo_hora}"
        elif es_reel:
            slot.formato, slot.pilar = F.REEL, "persona"
            slot.guion = guiones.pop(0) if guiones else None
            slot.motivo = f"Reel hablado (lo grabás vos). {motivo_hora}"
        else:
            slot.formato = F.CARRUSEL
            slot.pieza = _pieza_para("carrusel", usadas)
            slot.pilar = slot.pieza.pilar if slot.pieza else ""
            slot.motivo = f"Carrusel (se guarda y se comparte). {motivo_hora}"
        if slot.pieza:
            usadas.add(slot.pieza.pk)
        nuevos.append(slot)

    con_feed = {s.fecha for s in nuevos} | dias_ocupados
    restantes = [c for c in candidatos if c[1] not in con_feed]
    restantes.sort(key=lambda c: -c[2])
    historias = []
    for d, fecha, _ in restantes[: cant["historias"]]:
        historias.append((d, fecha))
    # Si faltan días sin feed, las historias que sobran van el mismo día que un post, en otra franja.
    for slot in nuevos:
        if len(historias) >= cant["historias"]:
            break
        historias.append((slot.fecha.weekday(), slot.fecha))
    for d, fecha in historias:
        evitar = {s.hora.hour for s in nuevos if s.fecha == fecha}
        libre = _franja_libre(d, fecha, ahora, tabla, evitar)
        if not libre:
            continue
        franja, info = libre
        pieza = _pieza_para("historia", usadas)
        if pieza:
            usadas.add(pieza.pk)
        mismo_dia = bool(evitar)
        nuevos.append(SlotPublicacion(
            semana=semana, fecha=fecha, hora=calendario.hora(franja), formato=F.HISTORIA, pieza=pieza,
            pilar=pieza.pilar if pieza else "",
            motivo=("Historia para empujar el post del día." if mismo_dia else "Historia para no desaparecer los días sin post.")
            + f" {calendario.DIAS[d]} {franja:02d} h ({info['fuente']})",
        ))

    for s in nuevos:
        s.save()
        if s.pieza and s.pieza.estado != PiezaContenido.Estado.PUBLICADO:
            PiezaContenido.objects.filter(pk=s.pieza.pk).update(fecha=s.fecha, hora=s.hora)

    if avisar:
        radar._avisar(texto_telegram(semana)[:TELEGRAM_MAX])
    return sorted(fijos + nuevos, key=lambda s: (s.fecha, s.hora))


def _titulo(s: SlotPublicacion) -> str:
    if s.guion:
        return s.guion.titulo
    if s.pieza:
        return s.pieza.idea
    if s.formato == F.REEL:
        return "reel hablado (sin guion: corré manage.py guiones_reels)" if "hablado" in s.motivo else "reel animado (sin idea todavía: Jarvis la busca)"
    if s.formato == F.HISTORIA:
        return "historia libre: detrás de escena, caja de preguntas o compartí el último post"
    return "sin pieza: hay que sumar una idea de carrusel al banco"


def plan_semana(semana: date | None = None) -> dict[str, Any]:
    """Todo el plan como dict (para el panel, Telegram y Drive)."""
    semana = semana or semana_a_planificar()
    slots = list(SlotPublicacion.objects.filter(semana=semana).select_related("pieza", "guion"))
    tabla = calendario.puntajes()
    con_algo = {s.fecha for s in slots}
    sin_publicar = []
    for d in range(7):
        fecha = semana + timedelta(days=d)
        if fecha in con_algo:
            continue
        puntaje = calendario.puntaje_dia(d, tabla)
        sin_publicar.append({
            "dia": calendario.DIAS[d], "fecha": fecha.isoformat(),
            "motivo": f"descanso: es de los días que menos rinden (puntaje {puntaje:.2f})",
        })
    t = tendencias.vigentes()
    return {
        "semana": semana.isoformat(),
        "cantidades": cantidades(),
        "slots": [
            {
                "id": s.pk, "dia": calendario.DIAS[s.fecha.weekday()], "fecha": s.fecha.isoformat(),
                "hora": s.hora.strftime("%H:%M"), "formato": s.formato, "pilar": s.pilar, "motivo": s.motivo,
                "estado": s.estado, "titulo": _titulo(s),
                "pieza_id": s.pieza_id, "pieza_titulo": s.pieza.idea if s.pieza else "",
                "guion_id": s.guion_id, "guion_titulo": s.guion.titulo if s.guion else "",
            }
            for s in slots
        ],
        "mejores_horarios": calendario.mejores_horarios(5, tabla),
        "datos": calendario.resumen_datos(),
        "dias_sin_publicar": sin_publicar,
        "tendencias": {"reels": t.get("reels", []), "posts": t.get("posts", [])},
        "sonidos": t.get("sonidos", []),
        "resumen": texto_telegram(semana),
    }


_EMOJI = {F.REEL: "🎬", F.CARRUSEL: "🗂️", F.HISTORIA: "⏳", F.POST: "🖼️"}


def texto_telegram(semana: date) -> str:
    slots = list(SlotPublicacion.objects.filter(semana=semana).select_related("pieza", "guion"))
    if not slots:
        return f"🗓️ Plan de la semana del {semana:%d/%m}: no quedó nada para planificar."
    cant = cantidades()
    lineas = [f"🗓️ Plan de la semana del {semana:%d/%m}", f"{cant['reels']} reel(s) ({cant['animados']} animados), {cant['carruseles']} carrusel(es), {cant['historias']} historia(s) · {cant['motivo']}", ""]
    for s in slots:
        lineas.append(f"{_EMOJI.get(s.formato, '•')} {calendario.DIAS[s.fecha.weekday()].capitalize()} {s.fecha:%d/%m} {s.hora:%H:%M} · {s.formato}: {_titulo(s)}")
    libres = [calendario.DIAS[d] for d in range(7) if semana + timedelta(days=d) not in {s.fecha for s in slots}]
    if libres:
        lineas += ["", f"Sin publicar: {', '.join(libres)} (los que menos rinden)."]
    sonidos = tendencias.vigentes().get("sonidos") or []
    if sonidos:
        s = sonidos[0]
        lineas += ["", f"♪ Sonido para los reels: {s['cancion']} — {s['artista']} (en {s['reels_virales_que_lo_usan']} reels virales)"]
    horarios = calendario.mejores_horarios(3)
    lineas += ["", "Mejores horarios: " + ", ".join(f"{h['dia']} {h['hora']}" for h in horarios)]
    datos = calendario.resumen_datos()
    if not datos["publicaciones_propias"]:
        lineas.append("(Todavía sin métricas propias: los horarios salen de la competencia y un punto de partida.)")
    return "\n".join(lineas)


# --- día a día -------------------------------------------------------------------------------------


def recordatorio_del_dia() -> int:
    """09:00: lo que toca hoy (una vez por lugar). Devuelve cuántos lugares avisó."""
    hoy = timezone.localdate()
    slots = list(
        SlotPublicacion.objects.filter(fecha=hoy, estado__in=(E.SUGERIDO, E.LISTO), avisado__isnull=True)
        .select_related("pieza", "guion")
    )
    if not slots:
        return 0
    lineas = ["📌 Hoy toca publicar:"]
    for s in slots:
        lineas.append(f"{_EMOJI.get(s.formato, '•')} {s.hora:%H:%M} · {s.formato}: {_titulo(s)}")
        if s.guion:
            lineas.append(f"   Gancho: {s.guion.gancho}")
    sonidos = tendencias.vigentes().get("sonidos") or []
    if sonidos and any(s.formato == F.REEL for s in slots):
        lineas.append(f"♪ Si el reel va con música: {sonidos[0]['cancion']} — {sonidos[0]['artista']}")
    from .models import EntregaSemanal

    entrega = EntregaSemanal.objects.filter(semana=slots[0].semana).exclude(link="").first()
    if entrega:
        lineas.append(f"📁 Piezas y guiones en Drive: {entrega.link}")
    radar._avisar("\n".join(lineas)[:TELEGRAM_MAX])
    SlotPublicacion.objects.filter(pk__in=[s.pk for s in slots]).update(avisado=timezone.now())
    return len(slots)


def marcar_publicados() -> int:
    """Marca `publicado` los lugares de feed que Instagram muestra publicados ese día; los de feed de
    hace más de 2 días sin nada quedan `salteado` (las historias no se ven por la API)."""
    hoy = timezone.localdate()
    cambios = 0
    pendientes = SlotPublicacion.objects.filter(fecha__lt=hoy, estado__in=(E.SUGERIDO, E.LISTO)).exclude(formato=F.HISTORIA)
    for s in pendientes:
        inicio = timezone.make_aware(datetime.combine(s.fecha, datetime.min.time()))
        pubs = PublicacionIG.objects.filter(fecha__gte=inicio, fecha__lt=inicio + timedelta(days=1))
        quiere_reel = s.formato == F.REEL
        if any(((p.producto or "").upper() == "REELS") == quiere_reel for p in pubs):
            s.estado = E.PUBLICADO
        elif s.fecha < hoy - timedelta(days=2):
            s.estado = E.SALTEADO
        else:
            continue
        s.save(update_fields=["estado"])
        cambios += 1
    return cambios
