"""Landing en modo HTML (8.F1): fotos, referencias y validador del HTML que escribe Sonnet.

Todo puro/stdlib salvo `settings` para ubicar carpetas. Las reglas de validación son las de
"HTML válido" de `docs/COLA.md` (Fase 8) y las mismas que pide el prompt de 8.I1.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from django.conf import settings

MAX_HTML_BYTES = 1_500_000  # 1,5 MB
FONT_HOSTS = frozenset({"fonts.googleapis.com", "fonts.gstatic.com"})
NOINDEX_META = '<meta name="robots" content="noindex">'
STOCK_FILES = ["hero.webp", *(f"{i}.webp" for i in range(1, 7))]
REFERENCIAS_MAX = 3
COMPLETAR = "[COMPLETAR]"

# --- manifiesto compartido con diseno.mjs ---------------------------------------


def landing_dir() -> Path:
    base = Path(getattr(settings, "FACTORY_TEMPLATES_DIR", Path(settings.BASE_DIR) / "templates_repo"))
    return base / "landing"


def load_manifest() -> dict[str, Any]:
    """`templates_repo/landing/fotos.json`: lo lee también `lib/diseno.mjs` (una sola fuente)."""
    return json.loads((landing_dir() / "fotos.json").read_text(encoding="utf-8"))


def sin_tildes(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower().strip()


def resolve_rubro(rubro: str, manifest: dict[str, Any] | None = None) -> str:
    """Igual que `resolveRubro` de diseno.mjs: "Panadería y confitería" -> "gastronomia"."""
    manifest = manifest or load_manifest()
    if not isinstance(rubro, str) or not rubro.strip() or rubro.strip() == COMPLETAR:
        return "generico"
    norm = sin_tildes(rubro)
    for clave, pattern in manifest["rubros"]:
        if re.search(pattern, norm):
            return clave
    return "generico"


def resolve_juego(rubro_key: str, rubro_texto: str, manifest: dict[str, Any] | None = None) -> str:
    """Igual que `resolverJuegoDeFotos` de diseno.mjs."""
    manifest = manifest or load_manifest()
    subjuegos = manifest["subjuegos_por_familia"]
    norm = sin_tildes(rubro_texto) if isinstance(rubro_texto, str) else ""
    familias = list(subjuegos) if rubro_key == "generico" else [rubro_key]
    if norm:
        for familia in familias:
            for juego, pattern in subjuegos.get(familia, []):
                if re.search(pattern, norm):
                    return juego
    return manifest["juego_de_fotos"].get(rubro_key, "generico")


def stock_photos(juego: str) -> list[tuple[str, Path]]:
    """`[(src, archivo)]` del juego de stock (hero + 1..6) con `src` = `fotos/<juego>/<archivo>`."""
    folder = landing_dir() / "public" / "fotos" / juego
    return [(f"fotos/{juego}/{name}", folder / name) for name in STOCK_FILES if (folder / name).is_file()]


def resolve_tema(brand_profile: dict[str, Any] | None, rubro_key: str, manifest: dict[str, Any] | None = None) -> str:
    """`brand_profile.tema` si es uno de los 6 válidos; si no, el default del rubro."""
    manifest = manifest or load_manifest()
    temas = set(manifest["tema_por_rubro"].values()) | {"oscuro", "editorial", "calido", "color", "profesional", "tipografico"}
    tema = (brand_profile or {}).get("tema") if isinstance(brand_profile, dict) else None
    if isinstance(tema, str) and tema in temas:
        return tema
    return manifest["tema_por_rubro"].get(rubro_key) or manifest["tema_por_rubro"]["generico"]


# --- referencias (inspo/) ---------------------------------------------------------

_TEMA_HEADING = re.compile(r"^##\s+.*\(`(?P<tema>[a-z]+)`\)\s*$")
_REF_LINE = re.compile(r"^\s*-\s+`(?P<path>[^`]+\.(?:webp|png|jpe?g))`\s*$")


def inspo_dir() -> Path:
    return Path(getattr(settings, "INSPO_DIR", Path(settings.BASE_DIR) / "inspo"))


def referencias_por_tema(estilos_md: str) -> dict[str, list[str]]:
    """Parsea `inspo/ESTILOS.md`: `{tema: [ruta relativa, ...]}` en el orden del documento."""
    out: dict[str, list[str]] = {}
    current: str | None = None
    for line in estilos_md.splitlines():
        heading = _TEMA_HEADING.match(line)
        if heading:
            current = heading.group("tema")
            out.setdefault(current, [])
            continue
        if line.startswith("## "):
            current = None
            continue
        ref = _REF_LINE.match(line)
        if ref and current:
            out[current].append(ref.group("path"))
    return out


def reference_images(tema: str, rubro_key: str, limit: int = REFERENCIAS_MAX) -> list[bytes]:
    """2–3 capturas de `inspo/` del tema (primero las de la carpeta del rubro). `[]` si no hay `inspo/`."""
    root = inspo_dir()
    try:
        by_tema = referencias_por_tema((root / "ESTILOS.md").read_text(encoding="utf-8"))
    except OSError:
        return []
    paths = by_tema.get(tema, [])
    ordered = [p for p in paths if p.split("/", 1)[0] == rubro_key] + [
        p for p in paths if p.split("/", 1)[0] != rubro_key
    ]
    out: list[bytes] = []
    for rel in ordered:
        try:
            out.append((root / rel).read_bytes())
        except OSError:
            continue
        if len(out) >= limit:
            break
    return out


# --- validador ----------------------------------------------------------------------

_EXTERNAL = re.compile(r"^(?:[a-z][a-z0-9+.-]*:)?//", re.I)
_CSS_URL = re.compile(r"""url\(\s*(['"]?)(?P<u>.*?)\1\s*\)""", re.I)
_CSS_IMPORT = re.compile(r"""@import\s+(?:url\(\s*)?['"]?(?P<u>[^'")\s;]+)""", re.I)
_HEAD_OPEN = re.compile(r"<head(\s[^>]*)?>", re.I)
_HTML_OPEN = re.compile(r"<html(\s[^>]*)?>", re.I)
_WA_RE = re.compile(r"^https://wa\.me/(?P<num>[^/?#]*)", re.I)
_WA_DIGITS = re.compile(r"^\d{8,15}$")
SRC_TAGS = {"img", "source", "video", "audio", "track", "embed", "input", "image", "object"}
# Atributos con URL donde un `javascript:` se ejecuta. El navegador ignora espacios y controles
# (`java\tscript:` vale), así que se comparan sin ellos.
URL_ATTRS = {"href", "src", "action", "formaction", "xlink:href", "data", "poster", "background", "srcset", "cite"}
_SIN_ESPACIOS = re.compile(r"[\x00-\x20]+")


def _es_javascript(value: str) -> bool:
    return _SIN_ESPACIOS.sub("", value).lower().startswith(("javascript:", "vbscript:"))


@dataclass
class _Scan:
    lang: str = ""
    has_html: bool = False
    has_body: bool = False
    in_title: bool = False
    title: str = ""
    noindex: bool = False
    viewport: bool = False
    in_style: bool = False
    css: list[str] = field(default_factory=list)  # <style> y style="" (para url()/@import)
    refs: list[tuple[str, str, str]] = field(default_factory=list)  # (tag, attr, valor)
    scripts_src: list[str] = field(default_factory=list)
    form_actions: list[str] = field(default_factory=list)
    iframes: list[str] = field(default_factory=list)
    wa_links: list[str] = field(default_factory=list)
    link_rels: list[tuple[str, str]] = field(default_factory=list)  # (rel, href)
    scripts_inline: int = 0
    peligros: list[str] = field(default_factory=list)  # <base>, refresh, on*=, javascript:, ...


class _Scanner(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.s = _Scan()

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        s = self.s
        if tag == "html":
            s.has_html = True
            s.lang = a.get("lang", "")
        elif tag == "body":
            s.has_body = True
        elif tag == "title":
            s.in_title = True
        elif tag == "meta":
            name = a.get("name", "").lower()
            if name == "robots" and "noindex" in a.get("content", "").lower():
                s.noindex = True
            if name == "viewport" and "width=device-width" in a.get("content", "").replace(" ", "").lower():
                s.viewport = True
        elif tag == "style":
            s.in_style = True
        elif tag == "script" and a.get("src"):
            s.scripts_src.append(a["src"])
        elif tag == "form" and "action" in a:
            s.form_actions.append(a["action"])
        elif tag == "iframe":
            s.iframes.append(a.get("src", ""))
        elif tag == "link":
            s.link_rels.append((a.get("rel", "").lower(), a.get("href", "")))
        if "style" in a:
            s.css.append(a["style"])
        if tag in SRC_TAGS and a.get("src"):
            s.refs.append((tag, "src", a["src"]))
        if tag in SRC_TAGS | {"img", "source"} and a.get("srcset"):
            for part in a["srcset"].split(","):
                url = part.strip().split(" ")[0]
                if url:
                    s.refs.append((tag, "srcset", url))
        if tag == "video" and a.get("poster"):
            s.refs.append((tag, "poster", a["poster"]))
        if tag == "a" and a.get("href"):
            m = _WA_RE.match(a["href"].strip())
            if m:
                s.wa_links.append(m.group("num"))
        self._peligros(tag, a)

    def _peligros(self, tag: str, a: dict[str, str]) -> None:
        """Lo que la CSP del preview bloquea o lo que sirve para redirigir o colar código."""
        s = self.s
        if tag == "base":
            s.peligros.append("<base> no permitido: cambia a dónde apuntan todos los links")
        elif tag == "meta" and a.get("http-equiv", "").strip().lower() == "refresh":
            s.peligros.append('<meta http-equiv="refresh"> no permitido: redirige la página')
        elif tag in ("object", "embed"):
            s.peligros.append(f"<{tag}> no permitido")
        elif tag == "script" and not a.get("src"):
            s.scripts_inline += 1
        for name, value in a.items():
            if name.startswith("on"):
                s.peligros.append(f"atributo {name} no permitido: la página va sin JavaScript")
            elif name == "formaction":
                s.peligros.append("atributo formaction no permitido")
            if name in URL_ATTRS and _es_javascript(value):
                s.peligros.append(f"<{tag} {name}> con javascript: no permitido")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag == "title":
            self.s.in_title = False
        elif tag == "style":
            self.s.in_style = False

    def handle_data(self, data):
        if self.s.in_title:
            self.s.title += data
        if self.s.in_style:
            self.s.css.append(data)


def _host(url: str) -> str:
    return (urlsplit(url.strip() if not url.strip().startswith("//") else "https:" + url.strip()).hostname or "").lower()


def _normalize_src(src: str) -> str:
    src = src.strip().split("#", 1)[0].split("?", 1)[0]
    while src.startswith("./"):
        src = src[2:]
    return src.lstrip("/")


def inject_noindex(html: str) -> str:
    """Agrega `<meta name="robots" content="noindex">` dentro de `<head>` (o crea uno)."""
    if _HEAD_OPEN.search(html):
        return _HEAD_OPEN.sub(lambda m: m.group(0) + NOINDEX_META, html, count=1)
    html_tag = _HTML_OPEN.search(html)
    block = f"<head>{NOINDEX_META}</head>"
    if html_tag:
        return html[: html_tag.end()] + block + html[html_tag.end():]
    return block + html


def validate_landing_html(
    html: str,
    allowed_srcs: list[str] | set[str],
    *,
    has_direccion: bool = False,
    has_whatsapp: bool = False,
) -> tuple[str, list[str]]:
    """Valida el HTML de la landing. Devuelve `(html, errores)`.

    `html` puede traer `noindex` inyectado (única corrección automática); el resto de las
    reglas son errores con un mensaje que se le devuelve al modelo en el reintento."""
    errors: list[str] = []
    if not isinstance(html, str) or not html.strip():
        return html or "", ["el HTML está vacío"]
    size = len(html.encode("utf-8"))
    if size > MAX_HTML_BYTES:
        errors.append(f"el HTML pesa {size} bytes y el máximo es {MAX_HTML_BYTES} (1,5 MB): achicalo")
    scanner = _Scanner()
    try:
        scanner.feed(html)
        scanner.close()
    except Exception as exc:  # html.parser casi nunca lanza, pero no confiamos
        return html, [f"el HTML no se pudo leer: {exc}"]
    s = scanner.s
    allowed = {_normalize_src(x) for x in allowed_srcs}

    if not html.rstrip().lower().endswith("</html>"):
        errors.append("HTML incompleto: se cortó antes de </html>; devolvé el documento entero y más corto")
    if not re.match(r"\s*<!doctype\s+html", html, re.I):
        errors.append("falta <!doctype html> al principio")
    if not s.has_html or not s.has_body:
        errors.append("falta <html> o <body>: tiene que ser un documento completo")
    if not s.lang.lower().startswith("es"):
        errors.append('el <html> tiene que llevar lang="es"')
    if not s.title.strip():
        errors.append("falta un <title> con texto")
    if not s.viewport:
        errors.append('falta <meta name="viewport" content="width=device-width, initial-scale=1"> (responsive)')
    if COMPLETAR in html:
        errors.append("contiene [COMPLETAR]: si falta un dato, omití la sección o el botón")
    if not s.noindex:
        html = inject_noindex(html)

    # CSS inline: url(...) y @import
    css = "\n".join(s.css)
    css_urls = [m.group("u").strip() for m in _CSS_URL.finditer(css)] + [m.group("u") for m in _CSS_IMPORT.finditer(css)]
    for url in css_urls:
        if not url or url.startswith(("data:", "#")):
            continue
        if _EXTERNAL.match(url):
            if _host(url) not in FONT_HOSTS:
                errors.append(f"recurso externo no permitido en CSS: {url[:100]} (solo fonts.googleapis.com / fonts.gstatic.com)")
        elif _normalize_src(url) not in allowed:
            errors.append(f"el CSS usa una imagen que no recibiste: {url[:100]}")

    # <link>: solo estilos/preconnect de Google Fonts
    for rel, href in s.link_rels:
        if not href or href.startswith(("data:", "#")):
            continue
        if _EXTERNAL.match(href):
            if _host(href) not in FONT_HOSTS:
                errors.append(f"<link> externo no permitido: {href[:100]} (solo fonts.googleapis.com / fonts.gstatic.com)")
        elif "icon" not in rel:
            errors.append(f"<link> a un archivo que no existe en el build: {href[:100]} (CSS y JS van inline)")

    for src in s.scripts_src:
        errors.append(f"<script src> no permitido: {src[:100]} (la página va sin JavaScript)")
    if s.scripts_inline:
        errors.append(
            "<script> no permitido: la página va sin JavaScript (el preview lo bloquea); "
            "menús y efectos con HTML y CSS"
        )
    errors.extend(s.peligros)

    for tag, attr, value in s.refs:
        value = value.strip()
        if not value or value.startswith(("data:", "blob:")):
            continue
        if _EXTERNAL.match(value):
            errors.append(f"<{tag} {attr}> externo no permitido: {value[:100]} (solo las fotos recibidas)")
        elif _normalize_src(value) not in allowed:
            errors.append(f"<{tag} {attr}> usa una imagen que no recibiste: {value[:100]}")

    for action in s.form_actions:
        if _EXTERNAL.match(action.strip()):
            errors.append(f"<form action> externo no permitido: {action[:100]}")

    for src in s.iframes:
        src = src.strip()
        ok_maps = (
            src.startswith("https://www.google.com/maps")
            and "output=embed" in src
        )
        if not ok_maps:
            errors.append(f"<iframe> no permitido: {src[:100]} (solo el embed de Google Maps)")
        elif not has_direccion:
            errors.append("<iframe> de Google Maps sin dirección del comercio: quitalo")

    for num in s.wa_links:
        if not _WA_DIGITS.match(num):
            errors.append(f"link de WhatsApp sin número real: https://wa.me/{num[:30]}")
        elif not has_whatsapp:
            errors.append("link de WhatsApp pero el comercio no tiene teléfono: quitá el botón")

    return html, _dedupe(errors)


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out
