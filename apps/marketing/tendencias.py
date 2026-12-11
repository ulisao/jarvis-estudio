"""Radar de virales (2026-12): qué está explotando en el nicho y qué sonidos se repiten.

Una vez por semana (dentro de `radar_semanal`, domingo 21:10), con `apify~instagram-hashtag-scraper`:

1. **Reels** de los hashtags de `TENDENCIAS_HASHTAGS` (`TENDENCIAS_REELS_POR_HASHTAG` por hashtag) y
   **posts** (`TENDENCIAS_POSTS_POR_HASHTAG`). Costo: USD 0,0026 por resultado (plan Free); con los
   defaults (6 hashtags × 6 reels + 6 × 4 posts) son 60 resultados, ~USD 0,16 por semana, con el tope
   de Apify (`APIFY_TOPE_MENSUAL_USD`) compartido con leads y el radar.
2. `puntaje` = interacción por día desde que salió (likes + 2 × comentarios + vistas / 20), así un
   post de ayer con 2.000 likes le gana a uno de hace un mes con 5.000. Se guardan los mejores
   `TENDENCIAS_GUARDAR` de cada tipo de los últimos `TENDENCIAS_DIAS` días.
3. **Sonidos**: en los reels leídos, los audios que no son originales se agrupan por `audio_id`;
   `usos` = en cuántos reels virales aparece. Son los que conviene usar en un reel de la semana.

Todo es lectura de contenido público; nada se publica ni se contacta a nadie.
"""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import httpx
from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from core import costs
from core.contracts import BudgetExceeded

from .models import Tendencia

log = logging.getLogger(__name__)

PROVEEDOR = "apify"
ACTOR = "apify~instagram-hashtag-scraper"
RUN_SYNC_URL = f"https://api.apify.com/v2/acts/{ACTOR}/run-sync-get-dataset-items"
USD_POR_RESULTADO = Decimal("0.0026")
CONCEPTO = "marketing_tendencias"
TIMEOUT_S = 300.0


class TendenciasError(RuntimeError):
    """Falló la lectura (sin token, Apify respondió mal). El mensaje nunca lleva el token."""


def _cfg(nombre: str, default: Any) -> Any:
    return getattr(settings, nombre, default)


def hashtags() -> list[str]:
    crudo = str(_cfg("TENDENCIAS_HASHTAGS", "") or "")
    vistos: list[str] = []
    for h in re.split(r"[\s,;]+", crudo):
        h = h.strip().lstrip("#").lower()
        if h and re.fullmatch(r"[\wáéíóúñ]{2,60}", h) and h not in vistos:
            vistos.append(h)
    from .aprender import hashtags_ignorados

    ignorados = hashtags_ignorados()  # los que Ulises dijo que traen ruido
    return [h for h in vistos if h not in ignorados][:12]


def _entero(v: Any) -> int | None:
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 else None


def _limpio(texto: Any, largo: int) -> str:
    return re.sub(r"\s+", " ", str(texto or "")).replace("<", "‹").replace(">", "›").strip()[:largo]


def puntaje(likes: int | None, comentarios: int | None, vistas: int | None, fecha, ahora=None) -> float:
    """Interacción por día desde que salió (mínimo medio día, así lo de hoy no explota el número)."""
    base = (likes or 0) + 2 * (comentarios or 0) + (vistas or 0) / 20
    if not fecha:
        return round(base / 30, 2)
    ahora = ahora or timezone.now()
    dias = max((ahora - fecha).total_seconds() / 86400, 0.5)
    return round(base / dias, 2)


# --- lectura ---------------------------------------------------------------------------------------


def _correr(http: httpx.Client, token: str, tipo: str, limite: int, tags: list[str]) -> list[dict[str, Any]]:
    estimado = USD_POR_RESULTADO * limite * len(tags)
    if not costs.allow(PROVEEDOR, estimado):
        raise BudgetExceeded("tope de Apify del mes agotado")
    cobrados, estado = 0, "error"
    try:
        try:
            resp = http.post(
                RUN_SYNC_URL,
                headers={"Authorization": f"Bearer {token}"},
                json={"hashtags": tags, "resultsType": tipo, "resultsLimit": limite},
                timeout=TIMEOUT_S,
            )
        except httpx.HTTPError as exc:
            estado = "sin_conexion"
            raise TendenciasError(f"Apify: error de red ({type(exc).__name__})") from None
        if resp.status_code >= 400:
            estado = f"http_{resp.status_code}"
            cobrados = 0
            raise TendenciasError(f"Apify respondió {resp.status_code}")
        try:
            items = resp.json()
        except ValueError:
            raise TendenciasError("Apify: respuesta que no es JSON") from None
        if not isinstance(items, list):
            raise TendenciasError("Apify: respuesta inesperada")
        items = [i for i in items if isinstance(i, dict) and not i.get("error")]
        cobrados, estado = len(items), "ok"
        return items
    finally:
        if cobrados:
            costs.track(PROVEEDOR, CONCEPTO, USD_POR_RESULTADO * cobrados, resultados=cobrados, tipo=tipo, status=estado)


def _fuente(raw: dict[str, Any], tags: list[str]) -> str:
    """El hashtag que trajo el post: el de `inputUrl` si viene, si no el primero de los pedidos que use."""
    url = str(raw.get("inputUrl") or "").rstrip("/")
    if "/explore/tags/" in url:
        return "#" + url.split("/")[-1][:100]
    propios = {str(h).lstrip("#").lower() for h in raw.get("hashtags") or [] if isinstance(h, str)}
    for t in tags:
        if t in propios:
            return f"#{t}"
    return ""


def _fila(raw: dict[str, Any], ahora, tags: list[str] = ()) -> dict[str, Any] | None:
    shortcode = str(raw.get("shortCode") or "").strip()
    if not shortcode or len(shortcode) > 40:
        return None
    fecha = parse_datetime(str(raw.get("timestamp") or "")) if raw.get("timestamp") else None
    likes = _entero(raw.get("likesCount"))  # -1 = ocultos -> None
    comentarios = _entero(raw.get("commentsCount"))
    vistas = _entero(raw.get("videoPlayCount")) or _entero(raw.get("igPlayCount")) or _entero(raw.get("videoViewCount"))
    es_reel = str(raw.get("productType") or "").lower() == "clips" or str(raw.get("type") or "").lower() == "video"
    musica = raw.get("musicInfo") if isinstance(raw.get("musicInfo"), dict) else {}
    return {
        "tipo": Tendencia.Tipo.REEL if es_reel else Tendencia.Tipo.POST,
        "fuente": _fuente(raw, tags),
        "shortcode": shortcode,
        "url": str(raw.get("url") or f"https://www.instagram.com/p/{shortcode}/")[:300],
        "cuenta": _limpio(raw.get("ownerUsername"), 60),
        "caption": _limpio(raw.get("caption"), 1500),
        "fecha": fecha,
        "likes": likes, "comentarios": comentarios, "vistas": vistas,
        "puntaje": puntaje(likes, comentarios, vistas, fecha, ahora),
        "audio_id": str(musica.get("audio_id") or "")[:60],
        "cancion": _limpio(musica.get("song_name"), 200),
        "artista": _limpio(musica.get("artist_name"), 200),
        "original": bool(musica.get("uses_original_audio")),
    }


def leer(*, http: httpx.Client | None = None, semana: date | None = None) -> dict[str, int]:
    """Lee reels y posts de los hashtags, guarda los mejores y arma los sonidos.
    Devuelve `{"reels": n, "posts": n, "sonidos": n}`. Lanza `TendenciasError`/`BudgetExceeded`."""
    from .radar import lunes

    tags = hashtags()
    if not tags:
        return {"reels": 0, "posts": 0, "sonidos": 0}
    token = getattr(settings, "APIFY_TOKEN", "")
    if not token:
        raise TendenciasError("falta APIFY_TOKEN en .env")
    semana = semana or lunes()
    http = http or httpx.Client(timeout=TIMEOUT_S)
    ahora = timezone.now()
    desde = ahora - timedelta(days=int(_cfg("TENDENCIAS_DIAS", 30)))
    filas: list[dict[str, Any]] = []
    for tipo, limite in (("reels", int(_cfg("TENDENCIAS_REELS_POR_HASHTAG", 6))), ("posts", int(_cfg("TENDENCIAS_POSTS_POR_HASHTAG", 4)))):
        if limite <= 0:
            continue
        for raw in _correr(http, token, tipo, limite, tags):
            f = _fila(raw, ahora, tags)
            if f and (f["fecha"] is None or f["fecha"] >= desde):
                filas.append(f)
    return guardar(filas, semana)


def guardar(filas: list[dict[str, Any]], semana: date) -> dict[str, int]:
    guardar_n = int(_cfg("TENDENCIAS_GUARDAR", 10))
    Tendencia.objects.filter(semana=semana).delete()  # la lectura de la semana reemplaza a la anterior
    from .aprender import cuentas_ignoradas

    fuera = cuentas_ignoradas()  # "no es de mi rubro": ni se guardan ni cuentan para los sonidos
    unicas = {f["shortcode"]: f for f in filas if (f.get("cuenta") or "").lower() not in fuera}.values()
    out = {"reels": 0, "posts": 0, "sonidos": 0}
    for tipo, clave in ((Tendencia.Tipo.REEL, "reels"), (Tendencia.Tipo.POST, "posts")):
        mejores = sorted((f for f in unicas if f["tipo"] == tipo), key=lambda f: -f["puntaje"])[:guardar_n]
        for f in mejores:
            Tendencia.objects.create(
                semana=semana, **{k: v for k, v in f.items() if k not in ("original",)}
            )
        out[clave] = len(mejores)
    # Sonidos: audios no originales de los reels leídos (todos, no solo los guardados).
    sonidos: dict[str, dict[str, Any]] = defaultdict(lambda: {"usos": 0, "vistas": 0, "puntaje": 0.0})
    for f in unicas:
        if f["tipo"] != Tendencia.Tipo.REEL or f["original"] or not f["audio_id"]:
            continue
        s = sonidos[f["audio_id"]]
        s.update(cancion=f["cancion"], artista=f["artista"], url=f["url"], fuente=f["fuente"])
        s["usos"] += 1
        s["vistas"] += f["vistas"] or 0
        s["puntaje"] += f["puntaje"]
    ranking = sorted(sonidos.items(), key=lambda kv: (-kv[1]["usos"], -kv[1]["puntaje"]))[: max(guardar_n // 2, 3)]
    for audio_id, s in ranking:
        Tendencia.objects.create(
            semana=semana, tipo=Tendencia.Tipo.SONIDO, audio_id=audio_id, cancion=s["cancion"] or "(sin nombre)",
            artista=s["artista"], url=s["url"], fuente=s["fuente"], usos=s["usos"], vistas=s["vistas"],
            puntaje=round(s["puntaje"], 2),
        )
    out["sonidos"] = len(ranking)
    return out


# --- para el brief, las ideas y los guiones --------------------------------------------------------


def vigentes(dias: int = 10) -> dict[str, list[dict[str, Any]]]:
    """Lo último leído (de los últimos `dias`), listo para pasar a un prompt como datos."""
    ultima = Tendencia.objects.filter(semana__gte=timezone.localdate() - timedelta(days=dias)).order_by("-semana").first()
    if not ultima:
        return {}
    from .aprender import cuentas_ignoradas

    qs = Tendencia.objects.filter(semana=ultima.semana)
    if fuera := cuentas_ignoradas():
        qs = qs.exclude(cuenta__in=fuera)

    def post(t: Tendencia) -> dict[str, Any]:
        return {
            "formato": t.tipo, "hashtag": t.fuente, "cuenta": f"@{t.cuenta}" if t.cuenta else "",
            "likes": t.likes, "comentarios": t.comentarios, "vistas": t.vistas,
            "por_dia": round(t.puntaje), "caption": _limpio(t.caption, 300), "url": t.url,
        }

    return {
        "reels": [post(t) for t in qs.filter(tipo=Tendencia.Tipo.REEL).order_by("-puntaje")[:6]],
        "posts": [post(t) for t in qs.filter(tipo=Tendencia.Tipo.POST).order_by("-puntaje")[:6]],
        "sonidos": [
            {"cancion": t.cancion, "artista": t.artista, "reels_virales_que_lo_usan": t.usos, "ejemplo": t.url}
            for t in qs.filter(tipo=Tendencia.Tipo.SONIDO).order_by("-usos", "-puntaje")[:5]
        ],
    }
