"""Pipeline de piezas (12.M2) y tanda semanal de ideas (S5). Lógica sin Celery: `tasks.py` la encola.

Solo se usan los puertos del registry (`get_llm_client`, `get_pieza_renderer`, `get_notifier`).
"""

from __future__ import annotations

import logging
import re
import shutil
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from apps.estudio.models import PiezaContenido
from core import costs
from core.contracts import BudgetExceeded, RenderError, registry
from core.contracts.guion import validar_guion
from core.contracts.ideas import FORMATOS, OBJETIVOS, PILARES, validar_idea

from . import calidad, contexto, critico, estrategia, radar
from .models import RenderPieza

log = logging.getLogger(__name__)

CONCEPTO_GUION = "marketing_guion"
FORMATOS_SOPORTADOS = ("carrusel", "historia", "reel")  # reel = animado con voz (2026-12); los hablados los graba Ulises
LOCK_S = 45 * 60  # más que el time_limit de tasks.generar_pieza (42 min)
_DOS_DIAS = 2 * 86400
RETENCION_DIAS = 30
_MD_ESPECIALES = re.compile(r"([\\_*`\[])")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")

R = RenderPieza.Estado


def esc(texto: Any, max_len: int | None = None) -> str:
    """Texto seguro para Markdown de Telegram (escapa `\\ _ * ` [`)."""
    t = " ".join(_CONTROL.sub("", str(texto or "")).split())
    if max_len is not None and len(t) > max_len:
        t = t[:max_len].rstrip() + "…"
    return _MD_ESPECIALES.sub(r"\\\1", t)


def _avisar(texto: str) -> None:
    try:
        registry.get_notifier().send(texto)
    except Exception:
        log.exception("marketing: no se pudo avisar por Telegram")


def _primer_aviso_del_dia(tipo: str) -> bool:
    return cache.add(f"marketing:aviso:{tipo}:{timezone.localdate().isoformat()}", 1, timeout=_DOS_DIAS)


# --- generar una pieza --------------------------------------------------------------


def _siguiente_version(pieza: PiezaContenido) -> int:
    ultima = RenderPieza.objects.filter(pieza=pieza).order_by("-version").values_list("version", flat=True).first()
    return (ultima or 0) + 1


def _fallar(render: RenderPieza, pieza: PiezaContenido, motivo: str, *, avisar: bool = True) -> RenderPieza:
    render.estado = R.FALLIDO
    render.error = motivo[:1000]
    render.save()
    if avisar:
        _avisar(f"⚠️ No pude generar «{esc(pieza.idea, 80)}» (v{render.version}): {esc(motivo, 300)}")
    return render


TRABADO_S = LOCK_S + 5 * 60  # en curso sin moverse más que esto: el worker murió o se cortó


def liberar_trabados(pieza: PiezaContenido | None = None) -> int:
    """Renders `pendiente`/`renderizando` que no se tocan hace más de `TRABADO_S` pasan a `fallido`.
    Pasaba cuando un error inesperado (o un reinicio del worker) cortaba la tarea a mitad de camino:
    la versión quedaba "Renderizando" para siempre y el panel no dejaba regenerar."""
    limite = timezone.now() - timedelta(seconds=TRABADO_S)
    qs = RenderPieza.objects.filter(estado__in=(R.PENDIENTE, R.RENDERIZANDO), actualizado__lt=limite)
    if pieza is not None:
        qs = qs.filter(pieza=pieza)
    return qs.update(
        estado=R.FALLIDO, actualizado=timezone.now(),
        error="Se cortó a mitad de camino (el worker falló o se reinició). Generala de nuevo.",
    )


def generar(pieza_id: int) -> RenderPieza | None:
    """Genera una versión nueva de la pieza: guion (Sonnet) → render → `listo`. Devuelve el render
    (o None si no hay nada que hacer: apagado, pieza inexistente o ya en curso). Los fallos dejan el
    render `fallido` con aviso y no tocan la pieza."""
    if not settings.MARKETING_ACTIVO:
        return None
    pieza = PiezaContenido.objects.filter(pk=pieza_id).first()
    if pieza is None:
        log.warning("marketing: la pieza %s no existe", pieza_id)
        return None
    clave = f"marketing:lock:pieza:{pieza.pk}"
    if not cache.add(clave, 1, timeout=LOCK_S):
        log.info("marketing: la pieza %s ya se está generando", pieza.pk)
        return None
    try:
        return _generar(pieza)
    except Exception as exc:
        # Nada puede dejar la versión colgada en "Renderizando": el panel no dejaría regenerar.
        log.exception("marketing: error inesperado generando la pieza %s", pieza.pk)
        render = (
            RenderPieza.objects.filter(pieza=pieza, estado__in=(R.PENDIENTE, R.RENDERIZANDO)).order_by("-version").first()
        )
        if render is None:
            raise
        return _fallar(render, pieza, f"Error inesperado: {type(exc).__name__}: {exc}")
    finally:
        cache.delete(clave)


def _texto_visible(guion: dict[str, Any], pieza: PiezaContenido) -> str:
    """Título de portada + título de la primera placa del guion (lo que se ve primero)."""
    escenas = guion.get("escenas") or []
    portada = next((e for e in escenas if e.get("componente") == "portada"), {})
    placa = next((e for e in escenas if e.get("componente") == "placa"), {})
    frase = next((e for e in escenas if e.get("componente") == "frase"), {})
    textos = (portada.get("titulo"), placa.get("titulo"), frase.get("texto"))
    return " ".join(str(t).replace("*", "") for t in textos if t)


def _errores_guion(data: dict[str, Any], pieza: PiezaContenido) -> list[str]:
    """Schema + formato de la pieza + grabación subida (lo mismo para el guion y sus reescrituras)."""
    errores = validar_guion(data, assets_dir=contexto.public_dir())
    if not errores and data.get("formato") != pieza.formato:
        errores = [f'el guion es de formato "{data.get("formato")}" y la pieza es "{pieza.formato}"']
    if not errores:
        subida = contexto.grabacion(pieza)
        errores = [
            f'el asset "{n}" no existe: la grabación de esta pieza no está subida'
            for n in contexto.grabaciones_referidas(data)
            if subida is None or subida.name != n
        ]
    return errores


def _guion_repetido(guion: dict[str, Any], pieza: PiezaContenido) -> tuple[PiezaContenido, float] | None:
    """La pieza existente más parecida (≥ `UMBRAL_SIMILITUD`) al texto visible del guion, o None."""
    texto = _texto_visible(guion, pieza)
    if not texto:
        return None
    mejor = None
    for otra in estrategia.piezas_que_cuentan().exclude(pk=pieza.pk):
        s = estrategia.similitud(texto, pieza.tema, otra.idea, otra.tema)
        if s >= estrategia.UMBRAL_SIMILITUD and (mejor is None or s > mejor[1]):
            mejor = (otra, s)
    return mejor


def _generar(pieza: PiezaContenido) -> RenderPieza:
    version = _siguiente_version(pieza)
    previo = RenderPieza.objects.filter(pieza=pieza, version=version - 1).first()
    feedback = (previo.motivo_rechazo if previo else "") or None
    if feedback is None and previo is not None and previo.estado == R.FALLIDO and previo.error:
        # Reintento automático (preparar.py): el error del intento anterior le sirve de guía al guion.
        feedback = f"El intento anterior no sirvió por esto, evitalo: {previo.error[:600]}"
    render = RenderPieza.objects.create(pieza=pieza, version=version, estado=R.PENDIENTE)

    if pieza.formato not in FORMATOS_SOPORTADOS:
        return _fallar(render, pieza, f"formato no soportado: «{pieza.formato or 'sin formato'}» (el agente genera carrusel, historia o reel)")

    tope = costs.to_usd(settings.MARKETING_TOPE_MENSUAL_USD)
    if costs.month_total_for(CONCEPTO_GUION) >= tope:
        return _fallar(
            render, pieza, f"Tope mensual de marketing alcanzado (US$ {tope:.2f})",
            avisar=_primer_aviso_del_dia("tope_mensual"),
        )

    render.estado = R.RENDERIZANDO
    render.save()
    datos = {
        "idea": pieza.idea, "pilar": pieza.pilar, "formato": pieza.formato, "objetivo": pieza.objetivo,
        "rubro": pieza.rubro, "texto": pieza.texto, "cta": pieza.cta, "es_demo": pieza.es_demo,
    }
    try:
        resultado = registry.get_llm_client().generate_guion(datos, contexto.contexto_guion(pieza), feedback=feedback)
    except BudgetExceeded:
        return _fallar(render, pieza, "Sin presupuesto de Sonnet")
    except Exception as exc:
        log.exception("marketing: falló el guion de la pieza %s", pieza.pk)
        return _fallar(render, pieza, f"No se pudo escribir el guion: {type(exc).__name__}: {exc}")
    render.guion = resultado.data
    render.usd = Decimal(str(resultado.usd or 0))
    render.save()

    errores = _errores_guion(resultado.data, pieza)
    if errores:
        return _fallar(render, pieza, "Guion inválido: " + "; ".join(errores[:8]))

    repetida = _guion_repetido(resultado.data, pieza)
    if repetida is not None:
        otra, _ = repetida
        render.motivo_rechazo = f"Repetía «{otra.idea}»: escribí un guion con otro ángulo y otro título."
        return _fallar(render, pieza, f"Guion repetido: se parece a la pieza «{otra.idea}» (id {otra.pk})")

    def regenerar(texto: str):
        """Una reescritura pedida por el crítico: None si no valida, se repite o no hay presupuesto."""
        if costs.month_total_for(CONCEPTO_GUION) >= tope:
            return None
        try:
            nuevo = registry.get_llm_client().generate_guion(datos, contexto.contexto_guion(pieza), feedback=texto)
        except Exception as exc:  # BudgetExceeded incluido: se queda la versión anterior
            log.warning("marketing: la reescritura del crítico falló (%s)", type(exc).__name__)
            return None
        if _errores_guion(nuevo.data, pieza) or _guion_repetido(nuevo.data, pieza) is not None:
            return None
        return nuevo

    resultado, critica_final, extra = critico.mejorar(resultado, datos, regenerar)
    render.guion = resultado.data
    render.critica = critica_final
    render.usd += extra
    render.save()

    guion = resultado.data
    if guion.get("formato") == "reel":
        guion = _con_voz(guion, pieza, version)
        errores = validar_guion(guion, assets_dir=contexto.public_dir())
        if errores:
            return _fallar(render, pieza, "Guion con voz inválido: " + "; ".join(errores[:8]))
        render.guion = guion
        render.save()

    destino = f"marketing/{pieza.pk}/{version}"
    try:
        archivos = registry.get_pieza_renderer().render(guion, destino)
    except RenderError as exc:
        return _fallar(render, pieza, f"Falló el render: {exc}")
    except Exception as exc:
        log.exception("marketing: falló el render de la pieza %s", pieza.pk)
        return _fallar(render, pieza, f"Falló el render: {type(exc).__name__}: {exc}")

    if getattr(settings, "MARKETING_CONTROL_CALIDAD", True):
        problemas = calidad.revisar(guion, list(archivos))
        if problemas:
            render.archivos = list(archivos)
            return _fallar(render, pieza, "Control de calidad: " + "; ".join(problemas[:5]))

    render.archivos = list(archivos)
    render.estado = R.LISTO
    render.error = ""
    render.save()
    campos = []
    if pieza.estado == PiezaContenido.Estado.IDEA:
        pieza.estado = PiezaContenido.Estado.BORRADOR
        campos.append("estado")
    caption = str(resultado.data.get("caption") or "").strip()
    if caption and not (pieza.caption or "").strip():
        pieza.caption = caption  # el que se publica; Ulises lo puede editar al aprobar
        campos.append("caption")
    if campos:
        pieza.save(update_fields=campos)
    _avisar(
        f"✅ Pieza lista: «{esc(pieza.idea, 80)}» ({esc(pieza.formato)}, v{version})\n"
        f"💵 US$ {render.usd:.2f}\nRevisala en el panel y aprobala o rechazala."
    )
    return render


def _con_voz(guion: dict[str, Any], pieza: PiezaContenido, version: int) -> dict[str, Any]:
    """Reel: le pone la voz (Piper local o Google TTS) y ajusta las duraciones; si no se puede, sale con subtítulos."""
    from . import voz

    if not voz.disponible():
        return voz.sin_voz(guion)
    try:
        return voz.locutar(guion, contexto.carpeta_pieza(pieza.pk), version)
    except Exception as exc:  # VozError o algo inesperado (p. ej. permisos de la carpeta de modelos)
        log.warning("marketing: reel %s sin voz: %s: %s", pieza.pk, type(exc).__name__, exc)
        if _primer_aviso_del_dia("voz"):
            _avisar(f"⚠️ El reel «{esc(pieza.idea, 80)}» salió sin voz: {esc(str(exc), 200)}")
        return voz.sin_voz(guion)


# --- aprobar / rechazar -------------------------------------------------------------


def aprobar(render: RenderPieza) -> RenderPieza:
    """`listo` → `aprobado`. Es la aprobación de Ulises: queda programada para subir a Instagram
    (`publicar.py`, solo con `IG_PUBLICAR_ACTIVO=true`). Sin este paso nada se publica."""
    with transaction.atomic():
        actual = RenderPieza.objects.select_for_update().get(pk=render.pk)
        if actual.estado != R.LISTO:
            raise ValueError(f"solo se aprueba un render listo (está {actual.estado})")
        actual.estado = R.APROBADO
        actual.save()
        # Si el plan semanal ya le dio día y hora, aprobar = programar: la publicación del día la
        # manda a Telegram a esa hora y el lugar del plan queda listo.
        PiezaContenido.objects.filter(
            pk=actual.pieza_id, fecha__isnull=False,
            estado__in=(PiezaContenido.Estado.IDEA, PiezaContenido.Estado.BORRADOR),
        ).update(estado=PiezaContenido.Estado.PROGRAMADO)
        from .models import SlotPublicacion

        SlotPublicacion.objects.filter(pieza_id=actual.pieza_id, estado=SlotPublicacion.Estado.SUGERIDO).update(
            estado=SlotPublicacion.Estado.LISTO
        )
        # Aprobar = autorizar la subida a Instagram (a la hora del plan o con "Publicar ahora").
        from . import publicar

        publicar.programar(actual)
    render.estado = R.APROBADO
    return render


def rechazar(render: RenderPieza, motivo: str) -> RenderPieza:
    """`listo`/`aprobado` → `rechazado` con motivo (sirve de feedback a la próxima versión); la
    pieza vuelve a `idea` si estaba en `borrador` (las programadas/publicadas no se tocan)."""
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValueError("el rechazo necesita un motivo")
    with transaction.atomic():
        actual = RenderPieza.objects.select_for_update().get(pk=render.pk)
        if actual.estado not in (R.LISTO, R.APROBADO):
            raise ValueError(f"solo se rechaza un render listo o aprobado (está {actual.estado})")
        actual.estado = R.RECHAZADO
        actual.motivo_rechazo = motivo
        actual.save()
        from .models import PublicacionProgramada as Prog

        Prog.objects.filter(render=actual, estado__in=(Prog.Estado.PROGRAMADA, Prog.Estado.ERROR)).update(
            estado=Prog.Estado.CANCELADA
        )
        PiezaContenido.objects.filter(pk=actual.pieza_id, estado=PiezaContenido.Estado.BORRADOR).update(
            estado=PiezaContenido.Estado.IDEA
        )
    render.estado, render.motivo_rechazo = R.RECHAZADO, motivo
    return render


# --- limpieza -----------------------------------------------------------------------


def _borrar_archivos(render: RenderPieza) -> None:
    """Borra `MEDIA_ROOT/marketing/<pieza>/<version>/`; nunca nada fuera de `MEDIA_ROOT`."""
    raiz = Path(settings.MEDIA_ROOT).resolve()
    carpeta = (raiz / "marketing" / str(render.pieza_id) / str(render.version)).resolve()
    if carpeta.is_dir() and carpeta.is_relative_to(raiz / "marketing"):
        shutil.rmtree(carpeta, ignore_errors=True)


def limpiar_renders(dias: int = RETENCION_DIAS) -> int:
    """Borra (fila y archivos) los renders `rechazado`/`fallido` sin cambios hace más de `dias`."""
    limite = timezone.now() - timedelta(days=dias)
    viejos = list(RenderPieza.objects.filter(estado__in=(R.RECHAZADO, R.FALLIDO), actualizado__lt=limite))
    for r in viejos:
        _borrar_archivos(r)
        r.delete()
    return len(viejos)


# --- ideas semanales ----------------------------------------------------------------


def contexto_ideas(cantidad: int) -> dict[str, Any]:
    ctx: dict[str, Any] = {
        "piezas_existentes": contexto.piezas_existentes(),
        "ranking": estrategia.ranking(),
        "mix": estrategia.mix(cantidad),
        "temas_recientes": estrategia.temas_recientes(),
        "menos_usados": estrategia.menos_usados(),
        "valores_permitidos": {"pilar": list(PILARES), "formato": list(FORMATOS), "objetivo": list(OBJETIVOS)},
    }
    brief = radar.brief_vigente()
    if brief:
        ctx["brief_mercado"] = brief
    from . import instagram_api

    propio = instagram_api.resumen_propio()
    if propio:
        ctx["propio"] = propio
    from . import tendencias

    virales = tendencias.vigentes()
    if virales.get("posts"):
        ctx["virales_del_nicho"] = virales["posts"][:5]
    from . import analisis

    try:
        patrones = analisis.para_ideas()
    except Exception:
        log.exception("marketing: no pude juntar los patrones del radar")
        patrones = []
    if patrones:
        ctx["patrones_mercado"] = patrones
    return ctx


def proponer_ideas_semana() -> list[int] | None:
    """Tanda semanal: Haiku propone ideas, `estrategia` filtra y se crean como `idea` en el banco
    (el `por_que` va en `texto`). Devuelve los ids creados (None si está apagado)."""
    if not settings.MARKETING_ACTIVO:
        return None
    cantidad = int(settings.MARKETING_IDEAS_POR_SEMANA)
    try:
        propuestas = registry.get_llm_client().proponer_ideas(contexto_ideas(cantidad), cantidad=cantidad)
    except BudgetExceeded:
        _avisar("⚠️ Sin presupuesto de Haiku: esta semana no propuse ideas de marketing.")
        return []
    except Exception as exc:
        log.exception("marketing: falló la tanda de ideas")
        _avisar(f"⚠️ No pude proponer las ideas de la semana: {esc(type(exc).__name__)}.")
        return []

    validas = [i for i in propuestas.ideas if not validar_idea(i)]
    aceptadas, descartadas = estrategia.filtrar_ideas(validas, cantidad)
    creadas = [
        PiezaContenido.objects.create(
            idea=i["idea"], estado=PiezaContenido.Estado.IDEA, semana=PiezaContenido.Semana.BANCO,
            pilar=i["pilar"], formato=i["formato"], objetivo=i["objetivo"], tema=i["tema"],
            texto=f"Por qué: {i['por_que']}",
        )
        for i in aceptadas
    ]
    if not creadas:
        return []
    # Sin aviso (2026-12): las ideas son insumo del plan semanal, no algo que Ulises tenga que leer.
    return [p.pk for p in creadas]


# --- piezas automáticas de la semana (2026-12) ----------------------------------------------------


def generar_piezas_semana(cantidad: int | None = None) -> list[int]:
    """Genera (guion + render) las `MARKETING_AUTOGENERAR` ideas más nuevas del banco que todavía no
    tienen render, una tras otra. Quedan `borrador` para que las apruebes; van a la carpeta de Drive.
    Devuelve los ids de los renders listos."""
    if not settings.MARKETING_ACTIVO:
        return []
    cantidad = int(settings.MARKETING_AUTOGENERAR if cantidad is None else cantidad)
    if cantidad <= 0:
        return []
    candidatas = (
        PiezaContenido.objects.filter(
            estado=PiezaContenido.Estado.IDEA, semana=PiezaContenido.Semana.BANCO, formato__in=FORMATOS_SOPORTADOS,
            renders__isnull=True,
        ).order_by("-id")[:cantidad]
    )
    listos = []
    for pieza in list(candidatas):
        render = generar(pieza.pk)
        if render is not None and render.estado == R.LISTO:
            listos.append(render.pk)
    return listos
