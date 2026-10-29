"""Instagram automático de un lead (leads-ig): encontrar el usuario, validarlo y guardar lo que se ve.

    r = enriquecer(lead_id)                # busca y valida (lo corre la tarea por lead)
    r = enriquecer(lead_id, usuario="x")   # manual (`/ig <lead> @x`): confirmado sin validar

De dónde sale el usuario, en orden:

1. `usuario` (manual) o el que el lead ya tenía `confirmado`: se lee el perfil sin validar.
2. Gratis, lo enlaza el propio comercio: la "web" de su ficha de Maps es un perfil de Instagram
   (`fuente: maps`) o su web enlaza a uno (`web_check["instagram"]`, `fuente: web`).
3. Google vía Apify (`google_apify`, `fuente: google`, USD 0,0055), si el comercio no enlaza ninguno
   o lo que enlaza no queda confirmado (la web puede enlazar a la agencia que la hizo).

En cada paso se leen hasta `IG_CANDIDATOS_MAX` perfiles (USD 0,003 cada uno), el que más se parece
primero, y cada uno se valida con `ig_match.evaluar`; queda el de más puntos (un `confirmado` corta).

Con `confirmado` o `dudoso` se guardan en el lead el usuario, `instagram_estado` e
`instagram_perfil` (nombre, bio, web, categoría, seguidores, foto de perfil y las `POSTS_GRILLA`
fotos más nuevas, ya descargadas: las URLs del CDN vencen); con `no_encontrado`, el estado, por qué
y los perfiles descartados. Si el perfil confirmado tiene una web de verdad y el lead no tiene
ninguna, pasa a ser su web y se chequea (`webcheck`, con el guard de SSRF).

Sin presupuesto (`BudgetExceeded`) o sin `APIFY_TOKEN` la excepción sube (la tarea la cuenta) y el
lead queda como estaba, así la próxima corrida lo vuelve a intentar; en el manual, el usuario ya
quedó guardado como `confirmado`.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import urlsplit

from django.conf import settings
from django.utils import timezone

from core.contracts.ports import (
    InstagramNotFound,
    InstagramPrivate,
    InvalidInstagramUsername,
    normalize_instagram_username,
)

from . import ig_match, webcheck
from .google_apify import ApifyGoogleSearch, candidatos_instagram, consulta_instagram
from .instagram import ApifyInstagramSource, PerfilIG, usuario_de_url
from .instagram_photos import DjangoInstagramPhotoStore
from .models import Lead

logger = logging.getLogger(__name__)

__all__ = ["Resultado", "enriquecer", "ya_enriquecido", "POSTS_GRILLA"]

CONFIRMADO, DUDOSO, NO_ENCONTRADO = ig_match.CONFIRMADO, ig_match.DUDOSO, ig_match.NO_ENCONTRADO
POSTS_GRILLA = 6
DEFAULT_CANDIDATOS = 1
_REDES_QUE_NO_SON_WEB = ("instagram", "whatsapp")


@dataclass
class Resultado:
    """Lo que pasó con un lead. `estado`: confirmado | dudoso | no_encontrado | salteado | no_existe."""

    lead_id: int
    estado: str
    nombre: str = ""
    usuario: str = ""
    fuente: str = ""
    puntos: int | None = None
    web_nueva: str = ""
    privada: bool = False

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class _Candidato:
    usuario: str
    fuente: str


@dataclass
class _Visto:
    candidato: _Candidato
    perfil: PerfilIG
    evaluacion: ig_match.Evaluacion
    confiable: bool = False
    descartados: list[dict[str, Any]] = field(default_factory=list)


def ya_enriquecido(lead: Lead) -> bool:
    """Ya pasó por acá (con cualquier resultado). Sin `actualizado`, la próxima lo vuelve a intentar."""
    return bool((lead.instagram_perfil or {}).get("actualizado"))


def _candidatos_maximos() -> int:
    return max(1, int(getattr(settings, "IG_CANDIDATOS_MAX", DEFAULT_CANDIDATOS)))


def _refrescar_webcheck(lead: Lead, webcheck_kwargs: dict[str, Any]) -> None:
    """Un chequeo de web de antes de leads-ig no trae `instagram`: se repite (es gratis) antes de
    pagar Google. Si falla, se sigue con lo que había."""
    check = lead.web_check or {}
    if not (lead.web or "").strip() or "instagram" in check or usuario_de_url(lead.web):
        return
    try:
        lead.web_check = webcheck.check_lead(lead.pk, **webcheck_kwargs)
    except Exception:
        logger.exception("Instagram automático: no se pudo volver a chequear la web del lead %s", lead.pk)


def _propios(lead: Lead) -> list[_Candidato]:
    """Los perfiles que enlaza el propio comercio (no cuestan nada encontrarlos)."""
    out: list[_Candidato] = []
    de_maps = usuario_de_url(lead.web)
    if de_maps:
        out.append(_Candidato(de_maps, "maps"))
    for crudo in (lead.web_check or {}).get("instagram") or []:
        try:
            usuario = normalize_instagram_username(crudo)
        except InvalidInstagramUsername:
            continue
        if all(c.usuario != usuario for c in out):
            out.append(_Candidato(usuario, "web"))
    # Si la web enlaza varios (el comercio y la agencia que la hizo), primero el que más se parece.
    out.sort(key=lambda c: -ig_match.similitud_nombre(lead, usuario=c.usuario))
    return out


def _de_google(lead: Lead, buscador: ApifyGoogleSearch) -> list[_Candidato]:
    candidatos = candidatos_instagram(buscador.buscar(consulta_instagram(lead.nombre, lead.localidad)))
    candidatos.sort(key=lambda c: -ig_match.similitud_nombre(lead, nombre_perfil=c.nombre, usuario=c.usuario))
    return [_Candidato(c.usuario, "google") for c in candidatos]


def _guardar_usuario_manual(lead: Lead, usuario: str) -> None:
    campos = ["instagram", "instagram_estado", "updated_at"]
    if lead.instagram != usuario:
        # Lo visto describía otra cuenta (como `set_instagram`): si después no hay presupuesto, el lead
        # queda sin `actualizado` y la próxima lo vuelve a leer.
        lead.brand_profile, lead.instagram_perfil = {}, {}
        campos += ["brand_profile", "instagram_perfil"]
    lead.instagram, lead.instagram_estado = usuario, CONFIRMADO
    lead.save(update_fields=campos)


def _leer(
    source: ApifyInstagramSource, lead: Lead, candidatos: list[_Candidato], confiable: bool
) -> tuple[_Visto | None, list[dict[str, Any]]]:
    """Lee los perfiles en orden: el mejor (o `None` si ninguno existe o se puede ver) y los descartados."""
    mejor: _Visto | None = None
    descartados: list[dict[str, Any]] = []
    for candidato in candidatos:
        try:
            perfil = source.fetch_perfil(candidato.usuario)
        except InstagramNotFound:
            descartados.append({"usuario": candidato.usuario, "motivo": "no existe"})
            continue
        except InstagramPrivate:
            if not confiable:  # privada: no se puede validar ni mirar
                descartados.append({"usuario": candidato.usuario, "motivo": "cuenta privada"})
                continue
            perfil = PerfilIG(candidato.usuario, privada=True)
        if confiable:
            senal = "cargado a mano" if candidato.fuente == "manual" else "ya confirmado"
            evaluacion = ig_match.Evaluacion(0, CONFIRMADO, [senal], 1.0)
        else:
            evaluacion = ig_match.evaluar(lead, perfil, candidato.fuente)
        visto = _Visto(candidato, perfil, evaluacion, confiable)
        if mejor is None or evaluacion.puntos > mejor.evaluacion.puntos:
            if mejor is not None:
                descartados.append(_descarte(mejor))
            mejor = visto
        else:
            descartados.append(_descarte(visto))
        if evaluacion.estado == CONFIRMADO:
            break
    return mejor, descartados


def _descarte(visto: _Visto) -> dict[str, Any]:
    return {"usuario": visto.candidato.usuario, "puntos": visto.evaluacion.puntos, "senales": visto.evaluacion.senales}


def _bajar_fotos(source: ApifyInstagramSource, store: DjangoInstagramPhotoStore, lead_id: int, perfil: PerfilIG) -> tuple[str, list[str]]:
    """Foto de perfil y hasta `POSTS_GRILLA` posts (si uno falla, sigue con el siguiente). Nunca lanza:
    sin fotos el resultado vale igual."""
    foto, posts = "", []
    try:
        datos = source.descargar_imagen(perfil.foto_url) if perfil.foto_url else None
        if datos:
            foto = store.save_foto_perfil(lead_id, datos)
        imagenes: list[bytes] = []
        for url in perfil.posts:
            if len(imagenes) >= POSTS_GRILLA:
                break
            datos = source.descargar_imagen(url)
            if datos:
                imagenes.append(datos)
        if imagenes:  # sin imágenes nuevas se conservan las que había
            posts = store.save_instagram_photos(lead_id, imagenes)
    except Exception:
        logger.exception("Instagram automático: no se pudieron guardar las fotos del lead %s", lead_id)
    return foto, [str(p).replace("\\", "/") for p in posts]


def _completar_web(lead: Lead, perfil: PerfilIG, webcheck_kwargs: dict[str, Any]) -> str:
    """La web del perfil pasa a ser la del lead si el lead no tiene ninguna. Devuelve la web nueva o ""."""
    web = (perfil.web or "").strip()
    if (lead.web or "").strip() or not web or len(web) > Lead._meta.get_field("web").max_length:
        return ""
    try:
        esquema = urlsplit(web).scheme.lower()
    except ValueError:
        return ""
    if esquema not in ("http", "https") or webcheck.red_social(web) in _REDES_QUE_NO_SON_WEB:
        return ""
    lead.web = web
    lead.save(update_fields=["web", "updated_at"])
    try:
        webcheck.check_lead(lead.pk, **webcheck_kwargs)
    except Exception:  # el chequeo no debería lanzar; si lo hace, la web igual quedó
        logger.exception("Instagram automático: falló el chequeo de la web nueva del lead %s", lead.pk)
    return web


def _guardar(lead: Lead, visto: _Visto, foto: str, posts: list[str]) -> None:
    perfil, evaluacion = visto.perfil, visto.evaluacion
    campos = ["instagram", "instagram_estado", "instagram_perfil", "updated_at"]
    if lead.instagram and lead.instagram != perfil.usuario:
        lead.brand_profile = {}  # describía otra cuenta (como `set_instagram`)
        campos.append("brand_profile")
    lead.instagram = perfil.usuario
    lead.instagram_estado = evaluacion.estado
    lead.instagram_perfil = {
        "usuario": perfil.usuario,
        "nombre": perfil.nombre[:200],
        "bio": perfil.bio[:1000],
        "web": perfil.web[:500],
        "categoria": perfil.categoria[:100],
        "seguidores": perfil.seguidores,
        "privada": perfil.privada,
        "foto_perfil": foto,
        "posts": posts,
        "fuente": visto.candidato.fuente,
        "puntos": None if visto.confiable else evaluacion.puntos,
        "senales": evaluacion.senales,
        "descartados": visto.descartados,
        "actualizado": timezone.now().isoformat(),
    }
    lead.save(update_fields=campos)


def _guardar_no_encontrado(lead: Lead, fuente: str, motivo: str, descartados: list[dict[str, Any]]) -> None:
    campos = ["instagram", "instagram_estado", "instagram_perfil", "updated_at"]
    if lead.instagram:
        lead.brand_profile = {}
        campos.append("brand_profile")
    lead.instagram = ""
    lead.instagram_estado = NO_ENCONTRADO
    lead.instagram_perfil = {
        "fuente": fuente,
        "motivo": motivo,
        "descartados": descartados,
        "actualizado": timezone.now().isoformat(),
    }
    lead.save(update_fields=campos)


def _motivo(descartados: list[dict[str, Any]]) -> str:
    if not descartados:
        return "Google no trajo ningún perfil de Instagram para el nombre y el pueblo"
    if any("puntos" in d for d in descartados):
        return "los perfiles que aparecieron no coinciden con el comercio"
    return "los perfiles que aparecieron no existen o son privados"


def enriquecer(
    lead_id: int,
    *,
    usuario: str = "",
    forzar: bool = False,
    source: ApifyInstagramSource | None = None,
    buscador: ApifyGoogleSearch | None = None,
    store: DjangoInstagramPhotoStore | None = None,
    webcheck_kwargs: dict[str, Any] | None = None,
) -> Resultado:
    """Busca, valida y guarda el Instagram de un lead (ver el docstring del módulo). Sin `forzar`, un
    lead que ya pasó por acá se saltea. Lanza `BudgetExceeded`, `InstagramNotConfigured`,
    `GoogleSearchNotConfigured`, `InstagramError` o `GoogleSearchError` (la tarea los cuenta)."""
    lead = Lead.objects.filter(pk=lead_id).first()
    if lead is None:
        return Resultado(lead_id, "no_existe")
    manual = normalize_instagram_username(usuario) if usuario else ""
    if not (forzar or manual) and ya_enriquecido(lead):
        return Resultado(lead.pk, "salteado", lead.nombre, lead.instagram, (lead.instagram_perfil or {}).get("fuente", ""))
    source = source or ApifyInstagramSource()

    # Pasos: (fuente si no aparece nadie, cómo conseguir los candidatos). Google solo corre si lo que
    # enlaza el propio comercio no confirmó (p. ej. la web enlaza a la agencia que la hizo).
    if manual:
        _guardar_usuario_manual(lead, manual)  # queda aunque después falle o no haya presupuesto
        confiable, pasos = True, [("manual", lambda: [_Candidato(manual, "manual")])]
    elif lead.instagram_estado == CONFIRMADO and lead.instagram:
        fuente = (lead.instagram_perfil or {}).get("fuente") or "manual"
        confiable, pasos = True, [(fuente, lambda: [_Candidato(lead.instagram, fuente)])]
    else:
        confiable = False
        _refrescar_webcheck(lead, webcheck_kwargs or {})
        pasos = [("web", lambda: _propios(lead)), ("google", lambda: _de_google(lead, buscador or ApifyGoogleSearch()))]
    maximo = 1 if confiable else _candidatos_maximos()

    mejor: _Visto | None = None
    descartados: list[dict[str, Any]] = []
    leidos: set[str] = set()
    fuente_final = ""
    for fuente_paso, conseguir in pasos:
        candidatos = [c for c in conseguir() if c.usuario not in leidos][:maximo]
        fuente_final = fuente_paso if not candidatos else candidatos[0].fuente
        if not candidatos:
            continue
        leidos.update(c.usuario for c in candidatos)
        visto, descartes = _leer(source, lead, candidatos, confiable)
        descartados += descartes
        if visto is not None and (mejor is None or visto.evaluacion.puntos > mejor.evaluacion.puntos):
            if mejor is not None:
                descartados.append(_descarte(mejor))
            mejor = visto
        elif visto is not None:
            descartados.append(_descarte(visto))
        if mejor is not None and mejor.evaluacion.estado == CONFIRMADO:
            break

    if mejor is None or mejor.evaluacion.estado == NO_ENCONTRADO:
        if mejor is not None:
            descartados.append(_descarte(mejor))
        _guardar_no_encontrado(lead, fuente_final, _motivo(descartados), descartados)
        puntos = max((d["puntos"] for d in descartados if "puntos" in d), default=None)
        return Resultado(lead.pk, NO_ENCONTRADO, lead.nombre, fuente=fuente_final, puntos=puntos)

    visto = mejor
    visto.descartados = descartados
    foto, posts = _bajar_fotos(source, store or DjangoInstagramPhotoStore(), lead.pk, visto.perfil)
    web_nueva = ""
    if visto.evaluacion.estado == CONFIRMADO:
        web_nueva = _completar_web(lead, visto.perfil, webcheck_kwargs or {})
    _guardar(lead, visto, foto, posts)
    return Resultado(
        lead.pk,
        visto.evaluacion.estado,
        lead.nombre,
        visto.perfil.usuario,
        visto.candidato.fuente,
        None if visto.confiable else visto.evaluacion.puntos,
        web_nueva,
        visto.perfil.privada,
    )
