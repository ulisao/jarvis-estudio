"""Dossier y demo automática de los mejores leads de la semana (13.D2).

Flujo (`correr_semana`, lunes 06:00, después de que el puntaje del domingo se recolectó):

1. Candidatos: hasta `DEMOS_POR_SEMANA` leads en `sugerido`/`contactar` con puntaje
   >= `DEMOS_SCORE_MIN` y sin dossier, del mejor puntaje al peor.
2. Dossier (Haiku + búsqueda web): qué vende, cómo vende hoy, dolores con fuente, qué necesita
   (`landing` | `bot_whatsapp` | `ecommerce` | `ninguno`), objeciones y frase de apertura.
3. Demo según la necesidad:
   - `landing`: HTML a medida con Sonnet (método del skill diseno-wow, estética de su Instagram;
     sus fotos van embebidas). `MEDIA_ROOT/demos/<lead_id>/index.html`.
   - `bot_whatsapp`: guion del bot con Haiku, mostrado como un chat en HTML.
   - `ecommerce`: **no se construye**. Le llega el aviso a Ulises con el botón "Construir igual"
     (`demo:<id>:construir`, ver `apps/bot/handlers/demos.py`), que arma una landing de tienda.
   - `ninguno`: solo el dossier.
4. Aviso por Telegram (texto + el HTML como documento). Jarvis nunca contacta al comercio.

Presupuesto: además del techo general de `core.costs`, lo que gastan dossier y demos en el mes
(`dossier.CONCEPTOS`) no pasa `DEMOS_TOPE_MENSUAL_USD`: antes de cada lead se reserva
`RESERVA_POR_LEAD_USD`.
"""

from __future__ import annotations

import base64
import html as html_lib
import logging
import mimetypes
from decimal import Decimal
from pathlib import Path
from typing import Any

from django.conf import settings
from django.db.models import Sum
from django.utils import timezone

from core import costs
from core.contracts import types as ct

from .models import Interaction, Lead

logger = logging.getLogger(__name__)

CALLBACK_PREFIX = "demo:"
RESERVA_POR_LEAD_USD = Decimal("0.80")  # peor caso: dossier con 4 búsquedas + landing de Sonnet
ESTADOS_CANDIDATOS = (ct.LeadStatus.SUGERIDO.value, ct.LeadStatus.CONTACTAR.value)
NECESIDAD_LABELS = {
    "landing": "Landing",
    "bot_whatsapp": "Bot de WhatsApp",
    "ecommerce": "Tienda online (e-commerce)",
    "ninguno": "Nada por ahora",
}
CONCEPTOS = ("dossier_lead", "dossier_busquedas", "demo_landing", "demo_bot")


# --- Configuración y presupuesto ---------------------------------------------------


def activo() -> bool:
    return bool(getattr(settings, "DEMOS_ACTIVO", True))


def por_semana() -> int:
    return max(int(getattr(settings, "DEMOS_POR_SEMANA", 3)), 0)


def tope_mes() -> Decimal:
    return costs.to_usd(getattr(settings, "DEMOS_TOPE_MENSUAL_USD", 6))


def gastado_mes(now=None) -> Decimal:
    from core.costs.models import ApiCost

    start, end = costs.month_bounds(now)
    total = ApiCost.objects.filter(
        proveedor="anthropic", concepto__in=CONCEPTOS, fecha__gte=start, fecha__lt=end
    ).aggregate(s=Sum("usd"))["s"]
    return costs.to_usd(total or 0)


def hay_presupuesto() -> bool:
    return gastado_mes() + RESERVA_POR_LEAD_USD <= tope_mes()


# --- Datos del lead ---------------------------------------------------------------


def candidatos(n: int | None = None) -> list[Lead]:
    n = por_semana() if n is None else n
    minimo = int(getattr(settings, "DEMOS_SCORE_MIN", 70))
    qs = Lead.objects.filter(status__in=ESTADOS_CANDIDATOS, score__gte=minimo, dossier={})
    return list(qs.order_by("-score", "id")[: max(n, 0)])


def _web_check_resumen(check: dict[str, Any]) -> dict[str, Any]:
    claves = ("exists", "final_url", "status", "https", "viewport", "whatsapp_link", "footer_year",
              "social_profile", "anuncios", "error")
    return {k: check[k] for k in claves if k in check}


def lead_payload(lead: Lead) -> dict[str, Any]:
    perfil = lead.instagram_perfil or {}
    ig: dict[str, Any] = {}
    if lead.instagram and lead.instagram_estado == Lead.IGEstado.CONFIRMADO:
        ig = {
            "usuario": lead.instagram,
            "bio": perfil.get("bio", ""),
            "categoria": perfil.get("categoria", ""),
            "seguidores": perfil.get("seguidores"),
        }
    return {
        "nombre": lead.nombre,
        "rubro": lead.rubro,
        "localidad": lead.localidad,
        "direccion": lead.direccion,
        "web": lead.web,
        "rating": lead.rating,
        "cantidad_resenas": lead.user_rating_count,
        "web_check": _web_check_resumen(lead.web_check or {}),
        "instagram": ig,
        "perfil_de_marca": lead.brand_profile or {},
        "motivo_del_puntaje": lead.motivo,
    }


def _media_root() -> Path:
    return Path(getattr(settings, "MEDIA_ROOT", None) or (Path(settings.BASE_DIR) / "media"))


def fotos(lead: Lead, maximo: int = 4) -> list[tuple[str, str]]:
    """Fotos guardadas de su Instagram (solo si está confirmado): `(media_type, base64)`."""
    if lead.instagram_estado != Lead.IGEstado.CONFIRMADO:
        return []
    base = (_media_root() / "instagram").resolve()
    out: list[tuple[str, str]] = []
    for rel in (lead.instagram_perfil or {}).get("posts") or []:
        path = (_media_root() / str(rel)).resolve()
        if base not in path.parents or not path.is_file():
            continue
        tipo = mimetypes.guess_type(path.name)[0] or ""
        if tipo not in ("image/jpeg", "image/png", "image/webp", "image/gif"):
            continue
        out.append((tipo, base64.b64encode(path.read_bytes()).decode()))
        if len(out) >= maximo:
            break
    return out


def contexto_demo(lead: Lead, necesidad: str) -> dict[str, Any]:
    telefono = ct.normalize_phone(lead.telefono)
    telefono = f"549{telefono}" if len(telefono) == 10 else ""  # formato de wa.me (celular de Argentina)
    return {
        "comercio": lead_payload(lead),
        "telefono_whatsapp": telefono,
        "dossier": {k: v for k, v in (lead.dossier or {}).items() if k not in ("fuentes", "usd", "busquedas")},
        "tipo_de_demo": "tienda online: catálogo destacado y pedido por WhatsApp" if necesidad == "ecommerce" else necesidad,
    }


# --- Demos -------------------------------------------------------------------------


def _carpeta(lead_id: int) -> Path:
    carpeta = _media_root() / "demos" / str(int(lead_id))
    carpeta.mkdir(parents=True, exist_ok=True)
    return carpeta


def ruta_demo(lead: Lead) -> Path | None:
    rel = (lead.demo or {}).get("archivo")
    if not rel:
        return None
    path = (_media_root() / rel).resolve()
    base = (_media_root() / "demos").resolve()
    return path if base in path.parents and path.is_file() else None


def html_bot(lead: Lead, demo: dict[str, Any]) -> str:
    """Página estática con la conversación de ejemplo del bot y sus preguntas frecuentes."""
    e = html_lib.escape
    burbujas = "\n".join(
        f'<div class="msg msg--{e(m["de"])}">{e(m["texto"]).replace(chr(10), "<br>")}</div>'
        for m in demo["conversacion"]
    )
    faqs = "\n".join(
        f"<details><summary>{e(f['pregunta'])}</summary><p>{e(f['respuesta'])}</p></details>"
        for f in demo["preguntas_frecuentes"]
    )
    return f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Bot de WhatsApp · {e(lead.nombre)}</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Instrument+Sans:wght@400;500&family=Instrument+Serif:ital@1&family=IBM+Plex+Mono&display=swap" rel="stylesheet">
<style>
:root{{--canvas:#0b141a;--panel:#111b21;--in:#202c33;--out:#005c4b;--ink:#e9edef;--muted:#8696a0;--accent:#25d366}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--canvas);color:var(--ink);font:16px/1.5 "Instrument Sans",system-ui,sans-serif}}
.wrap{{max-width:520px;margin:0 auto;min-height:100vh;display:flex;flex-direction:column}}
.kicker{{font:12px "IBM Plex Mono",monospace;text-transform:uppercase;letter-spacing:.12em;color:var(--muted);padding:14px 18px 0}}
header{{display:flex;gap:12px;align-items:center;padding:12px 18px 16px;background:var(--panel);border-bottom:1px solid #222d34}}
.avatar{{width:44px;height:44px;border-radius:999px;background:var(--accent);display:grid;place-items:center;color:#0b141a;font-weight:500}}
h1{{font-size:18px;font-weight:500;margin:0}}h1 em{{font-family:"Instrument Serif",serif;font-weight:400}}
.estado{{font-size:13px;color:var(--accent)}}
.chat{{flex:1;padding:18px;display:flex;flex-direction:column;gap:8px}}
.msg{{max-width:82%;padding:8px 12px;border-radius:12px;white-space:normal;animation:in .9s cubic-bezier(.19,1,.22,1) both}}
.msg--cliente{{align-self:flex-end;background:var(--out);border-top-right-radius:4px}}
.msg--bot{{align-self:flex-start;background:var(--in);border-top-left-radius:4px}}
@keyframes in{{from{{opacity:0;transform:translateY(8px)}}to{{opacity:1;transform:none}}}}
section{{padding:18px;border-top:1px solid #222d34}}h2{{font-size:14px;font-family:"IBM Plex Mono",monospace;text-transform:uppercase;letter-spacing:.1em;color:var(--muted);font-weight:400}}
details{{border-bottom:1px solid #222d34;padding:12px 0}}summary{{cursor:pointer;min-height:44px;display:flex;align-items:center}}details p{{color:var(--muted);margin:6px 0 0}}
footer{{padding:18px;font-size:13px;color:var(--muted)}}
</style></head><body><div class="wrap">
<div class="kicker">Demo de Estudio Baretta</div>
<header><div class="avatar">{e(lead.nombre[:1].upper())}</div><div><h1>{e(demo["nombre_bot"])} · <em>{e(lead.nombre)}</em></h1><div class="estado">en línea</div></div></header>
<div class="chat">
<div class="msg msg--bot">{e(demo["saludo"])}</div>
{burbujas}
</div>
<section><h2>Lo que responde solo</h2>{faqs}</section>
<section><h2>Cuándo pasa a una persona</h2><p>{e(demo["derivacion"])}</p></section>
<footer>Ejemplo armado por Estudio Baretta para {e(lead.nombre)}. Los datos se confirman con el comercio.</footer>
</div></body></html>"""


def _guardar_demo(lead: Lead, html: str, tipo: str, usd: float) -> None:
    path = _carpeta(lead.pk) / "index.html"
    path.write_text(html, encoding="utf-8")
    lead.demo = {
        "estado": "lista",
        "tipo": tipo,
        "archivo": str(path.relative_to(_media_root())),
        "usd": round(usd, 4),
        "creada": timezone.now().isoformat(),
    }


def _armar_landing(lead: Lead, llm, necesidad: str) -> tuple[str, float]:
    from apps.llm import dossier as dz

    imgs = fotos(lead)
    html, usd = llm.generar_demo_landing(contexto_demo(lead, necesidad), imgs)
    return dz.poner_fotos(html, [f"data:{mt};base64,{b64}" for mt, b64 in imgs]), usd


def procesar(lead: Lead, llm=None, *, forzar: bool = False) -> Lead:
    """Dossier (si no tiene) y demo según la necesidad. `forzar`: construye aunque sea e-commerce.
    Errores del modelo quedan en `lead.demo["error"]`; `BudgetExceeded` sube."""
    from apps.llm import dossier as dz
    from core.contracts.ports import BudgetExceeded

    if llm is None:
        from core.contracts.registry import get_llm_client

        llm = get_llm_client()
    if not lead.dossier:
        busquedas = int(getattr(settings, "DOSSIER_BUSQUEDAS_MAX", 4))
        try:
            lead.dossier = {**llm.investigar_lead(lead_payload(lead), max_busquedas=busquedas),
                            "creado": timezone.now().isoformat()}
        except dz.DossierInvalido as exc:
            logger.warning("demos: dossier inválido del lead %s: %s", lead.pk, exc)
            lead.dossier = {"error": str(exc)[:300], "creado": timezone.now().isoformat()}
            lead.save(update_fields=["dossier", "updated_at"])
            return lead
        lead.save(update_fields=["dossier", "updated_at"])
        Interaction.objects.create(
            lead=lead, kind=ct.InteractionKind.NOTA.value,
            text=f"Dossier: {lead.dossier.get('resumen', '')}"[:2000],
            extra={"origen": "dossier"},
        )
    necesidad = (lead.dossier or {}).get("necesidad")
    try:
        if necesidad == "ecommerce" and not forzar:
            lead.demo = {"estado": "a_confirmar", "tipo": "ecommerce"}
        elif necesidad in ("landing", "ecommerce"):
            html, usd = _armar_landing(lead, llm, necesidad)
            _guardar_demo(lead, html, necesidad, usd)
        elif necesidad == "bot_whatsapp":
            data, usd = llm.generar_demo_bot(contexto_demo(lead, necesidad))
            _guardar_demo(lead, html_bot(lead, data), necesidad, usd)
        else:
            lead.demo = {"estado": "no_aplica"}
    except BudgetExceeded:
        raise
    except dz.DemoInvalida as exc:
        logger.warning("demos: demo inválida del lead %s: %s", lead.pk, exc)
        lead.demo = {"estado": "error", "tipo": necesidad, "error": str(exc)[:300]}
    lead.save(update_fields=["demo", "updated_at"])
    return lead


# --- Aviso por Telegram ------------------------------------------------------------


def aviso(lead: Lead) -> tuple[str, ct.ButtonRows, list[ct.MediaItem]]:
    """Texto plano (sin Markdown), botones y adjuntos del aviso de un lead."""
    d, demo = lead.dossier or {}, lead.demo or {}
    lineas = [f"🔍 {lead.nombre} · {lead.localidad} · puntaje {lead.score} · #{lead.pk}"]
    if d.get("error"):
        lineas.append(f"No se pudo armar el dossier: {d['error']}")
        return "\n".join(lineas), [], []
    lineas += [d.get("resumen", ""), "", f"Necesita: {NECESIDAD_LABELS.get(d.get('necesidad'), d.get('necesidad'))}"]
    if d.get("por_que"):
        lineas.append(d["por_que"])
    for dolor in (d.get("dolores") or [])[:3]:
        fuente = f" ({dolor['fuente']})" if dolor.get("fuente") else ""
        lineas.append(f"• {dolor['texto']}{fuente}")
    if d.get("apertura"):
        lineas += ["", f"Para arrancar: {d['apertura']}"]
    buttons: ct.ButtonRows = []
    media: list[ct.MediaItem] = []
    estado = demo.get("estado")
    if estado == "a_confirmar":
        lineas += ["", "Necesita una tienda online: no la armé para no gastar. ¿La construyo igual?"]
        buttons = [[ct.Button("Construir igual", callback_data=f"{CALLBACK_PREFIX}{lead.pk}:construir")]]
    elif estado == "lista":
        path = ruta_demo(lead)
        if path is not None:
            lineas += ["", "La demo va adjunta (abrila en el celu)."]
            media = [ct.MediaItem(path=str(path), name=f"demo-{lead.pk}.html", kind="document")]
    elif estado == "error":
        lineas += ["", f"La demo falló: {demo.get('error', '')}"]
    return "\n".join(l for l in lineas if l is not None), buttons, media


def avisar(lead: Lead, notifier=None) -> None:
    if notifier is None:
        from core.contracts.registry import get_notifier

        notifier = get_notifier()
    texto, buttons, media = aviso(lead)
    try:
        notifier.send(texto, buttons or None)
        if media:
            notifier.send_media(media)
    except Exception:
        logger.exception("demos: no se pudo avisar el lead %s", lead.pk)


# --- Corrida semanal ---------------------------------------------------------------


def correr_semana(*, llm=None, notifier=None) -> dict[str, Any]:
    from core.contracts.ports import BudgetExceeded

    resumen: dict[str, Any] = {"procesados": [], "cortado": None, "errores": 0}
    if not activo():
        resumen["cortado"] = "apagado"
        return resumen
    for lead in candidatos():
        if not hay_presupuesto():
            resumen["cortado"] = "tope_demos"
            break
        try:
            procesar(lead, llm)
        except BudgetExceeded as exc:
            logger.warning("demos: sin presupuesto: %s", exc)
            resumen["cortado"] = "presupuesto"
            break
        except Exception:
            logger.exception("demos: falló el lead %s", lead.pk)
            resumen["errores"] += 1
            continue
        resumen["procesados"].append(lead.pk)
        avisar(lead, notifier)
    return resumen


def construir_confirmado(lead_id: int, *, llm=None, notifier=None) -> Lead | None:
    """Botón "Construir igual": arma la demo de un e-commerce que Ulises confirmó."""
    lead = Lead.objects.filter(pk=lead_id).first()
    if lead is None or (lead.demo or {}).get("estado") != "a_confirmar":
        return lead
    procesar(lead, llm, forzar=True)
    avisar(lead, notifier)
    return lead
