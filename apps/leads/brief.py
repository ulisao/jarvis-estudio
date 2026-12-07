"""Brief de un lead para llevar a Claude y diseñar la demo a mano (2026-12).

Ulises decidió que Jarvis no genere más demos en un solo intento: el diseño sale bien
iterando. Jarvis junta lo importante (datos del comercio, su Instagram, su estética, el dossier)
y lo deja en el panel como Markdown listo para copiar. Las fotos de su Instagram se bajan en un
zip aparte (`fotos_zip`) para pasárselas a Claude.

Python puro sobre el modelo: no llama a ninguna API ni gasta presupuesto.
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Any

from django.conf import settings

from .models import Lead

PEDIDOS = {
    "landing": (
        "Landing",
        "Quiero armar una **landing de demo** para mostrarle en persona, en el celular. "
        "Tiene que hacerle decir \"wow, esa es mi página\".",
    ),
    "bot_whatsapp": (
        "Bot de WhatsApp",
        "Quiero armar una **demo de bot de WhatsApp** para mostrarle: una conversación de ejemplo "
        "con sus clientes, lo que respondería solo y cuándo pasaría a una persona.",
    ),
    "ecommerce": (
        "Tienda online",
        "Necesita una **tienda online**. Antes de construir nada, quiero pensar con vos el alcance "
        "mínimo para mostrarle (catálogo destacado y pedido por WhatsApp, por ejemplo).",
    ),
    "ninguno": (
        "Nada por ahora",
        "Según la investigación no necesita nada urgente. Ayudame a ver si hay algo chico que "
        "valga la pena mostrarle, o si conviene dejarlo pasar.",
    ),
}

METODO = {
    "landing": [
        "Arrancá por el brief: qué siente su cliente en 3 segundos y cuál es la acción principal "
        "(escribir por WhatsApp, ver el catálogo, reservar).",
        "Proponé una tesis visual de 3 frases sacada de su estética real (fotos, colores y tono de "
        "su Instagram) y los tokens: tipografías con carácter, 1 color dominante + 1 acento.",
        "Mostrame 2 o 3 direcciones antes de construir la página entera, y después iteramos por "
        "secciones.",
        "Mobile first: se ve primero en 390 px. Botón de WhatsApp destacado.",
        "Nada de estética \"plantilla de IA\" (degradé violeta, íconos en cuadraditos, tres "
        "tarjetas iguales, todo centrado).",
    ],
    "bot_whatsapp": [
        "Arrancá por las 5 o 6 preguntas que más le hacen sus clientes, según el rubro y lo que "
        "se ve en su Instagram y sus reseñas.",
        "Después armamos el tono del bot (tiene que sonar como el comercio) y la conversación de "
        "ejemplo, y al final cómo mostrarlo (una pantalla tipo chat).",
    ],
    "ecommerce": [
        "Primero el alcance: qué productos mostrar y cómo se hace el pedido.",
        "Después la estética, igual que una landing: tesis visual, tokens y 2 o 3 direcciones.",
    ],
    "ninguno": [],
}

REGLAS = [
    "No inventes reseñas, números, precios, premios, años de trayectoria ni testimonios: usá solo "
    "lo que está acá. Donde falte un dato, poné un texto genérico honesto.",
    "Arriba, un aviso chico: \"Demo de Estudio Baretta\".",
]


def necesidad(lead: Lead) -> str:
    d = lead.dossier or {}
    if d.get("necesidad") in PEDIDOS and not d.get("error"):
        return d["necesidad"]
    servicio = lead.servicio_sugerido or ""
    if "bot" in servicio:
        return "bot_whatsapp"
    if "ecommerce" in servicio or "tienda" in servicio:
        return "ecommerce"
    return "landing"


def _linea(etiqueta: str, valor: Any) -> str | None:
    if valor in (None, "", [], {}):
        return None
    return f"- **{etiqueta}:** {valor}"


def _web(lead: Lead) -> str | None:
    if not lead.web:
        return "- **Web:** no tiene"
    check = lead.web_check or {}
    notas = []
    if check.get("exists") is False:
        notas.append("no carga")
    if check.get("https") is False:
        notas.append("sin https")
    if check.get("viewport") is False:
        notas.append("no está adaptada al celular")
    if check.get("whatsapp_link") is False:
        notas.append("sin botón de WhatsApp")
    if check.get("footer_year"):
        notas.append(f"año en el pie: {check['footer_year']}")
    extra = f" ({', '.join(notas)})" if notas else ""
    return f"- **Web:** {lead.web}{extra}"


def fotos(lead: Lead) -> list[Path]:
    """Fotos guardadas de su Instagram (solo si está confirmado), las aptas para web primero."""
    if lead.instagram_estado != Lead.IGEstado.CONFIRMADO:
        return []
    media = Path(getattr(settings, "MEDIA_ROOT", None) or (Path(settings.BASE_DIR) / "media"))
    base = (media / "instagram").resolve()
    rutas = []
    for rel in (lead.instagram_perfil or {}).get("posts") or []:
        path = (media / str(rel)).resolve()
        if base in path.parents and path.is_file():
            rutas.append(path)
    utiles = [i for i in (lead.brand_profile or {}).get("fotos_utiles") or [] if isinstance(i, int)]
    primero = [rutas[i] for i in utiles if 0 <= i < len(rutas)]
    return primero + [p for p in rutas if p not in primero]


def fotos_zip(lead: Lead) -> bytes | None:
    rutas = fotos(lead)
    if not rutas:
        return None
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for i, path in enumerate(rutas, start=1):
            zf.write(path, arcname=f"foto-{i}{path.suffix.lower()}")
    return buf.getvalue()


def nombre_archivo(lead: Lead, ext: str) -> str:
    from django.utils.text import slugify

    return f"brief-{slugify(lead.nombre)[:40] or lead.pk}.{ext}"


def brief(lead: Lead) -> str:
    """Markdown del brief, listo para pegar en Claude."""
    nec = necesidad(lead)
    titulo_pedido, pedido = PEDIDOS[nec]
    d = {} if (lead.dossier or {}).get("error") else (lead.dossier or {})
    perfil = lead.instagram_perfil or {}
    marca = lead.brand_profile or {}
    ig_ok = bool(lead.instagram) and lead.instagram_estado == Lead.IGEstado.CONFIRMADO

    out: list[str | None] = [
        f"# Brief: {lead.nombre}",
        "",
        "Soy Ulises, de Estudio Baretta (estudio de diseño y desarrollo web de Marcos Juárez, "
        "Córdoba). Le vendo en persona a comercios de la zona y les muestro una demo hecha para "
        "ellos. Este es uno de los comercios que voy a visitar.",
        "",
        f"## Lo que quiero ({titulo_pedido})",
        "",
        pedido,
    ]
    if d.get("por_que"):
        out += ["", f"Por qué: {d['por_que']}"]

    out += ["", "## El comercio", ""]
    out += [
        _linea("Nombre", lead.nombre),
        _linea("Rubro", lead.rubro),
        _linea("Localidad", lead.localidad),
        _linea("Dirección", lead.direccion),
        _linea("Teléfono", lead.telefono),
        _web(lead),
        _linea("Reseñas en Google", f"{lead.rating} ★ ({lead.user_rating_count or 0} reseñas)" if lead.rating else None),
    ]
    if ig_ok:
        seg = perfil.get("seguidores")
        out += [
            _linea("Instagram", f"https://instagram.com/{lead.instagram}"
                   + (f" ({seg} seguidores)" if seg else "")),
            _linea("Categoría en Instagram", perfil.get("categoria")),
            _linea("Bio", (perfil.get("bio") or "").replace("\n", " / ")),
        ]

    if d:
        out += ["", "## Lo que investigué", ""]
        if d.get("resumen"):
            out += [d["resumen"], ""]
        dolores = d.get("dolores") or []
        if dolores:
            out.append("Dolores:")
            for dolor in dolores:
                fuente = f" ({dolor['fuente']})" if dolor.get("fuente") else ""
                out.append(f"- {dolor.get('texto', '')}{fuente}")
            out.append("")
        datos = d.get("datos_para_demo") or {}
        if datos:
            out.append("Datos reales para usar en la demo:")
            for k, v in datos.items():
                if isinstance(v, list):
                    v = ", ".join(str(x) for x in v)
                out.append(f"- {str(k).replace('_', ' ')}: {v}")
            out.append("")
        if d.get("objeciones"):
            out.append("Objeciones que puede poner: " + "; ".join(d["objeciones"]))

    if marca.get("paleta") or marca.get("tono") or marca.get("estilo_fotos") or marca.get("destacados"):
        out += ["", "## Su estética (sacada de su Instagram)", ""]
        out += [
            _linea("Colores", ", ".join(marca.get("paleta") or [])),
            _linea("Tono", marca.get("tono")),
            _linea("Estilo de fotos", marca.get("estilo_fotos")),
            _linea("Lo que destacan", ", ".join(marca.get("destacados") or [])),
            _linea("Palabras clave", ", ".join(marca.get("palabras_clave") or [])),
        ]
    n_fotos = len(fotos(lead))
    if n_fotos:
        out += ["", f"Te paso {n_fotos} fotos de su Instagram (las primeras son las mejores para una web)."]

    metodo = METODO.get(nec) or []
    if metodo:
        out += ["", "## Cómo trabajamos", ""]
        out += [f"{i}. {paso}" for i, paso in enumerate(metodo, start=1)]
    out += ["", "## Reglas", ""] + [f"- {r}" for r in REGLAS]
    if lead.motivo:
        out += ["", "---", "", f"Por qué Jarvis lo eligió: {lead.motivo}"]
    return "\n".join(l for l in out if l is not None).strip() + "\n"
