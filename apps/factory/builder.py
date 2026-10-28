"""`TemplateServiceBuilder`: implementación de `ServiceBuilder` (3.F4).

`build(kind, lead_id)`:

1. Contexto del lead: ficha + `web_check` + notas (`repo.get` + `repo.interactions`).
0. Landing con `LANDING_MODO == "html"` (8.F1): Sonnet escribe `index.html` a partir de las
   fotos (IG o stock) y referencias de `inspo/`; se valida (`landing_html.py`) con 1 reintento
   y se publica sin compilar. Si falla (HTML inválido x2, sin presupuesto, error del SDK) cae al
   flujo de plantilla de abajo y deja el motivo en `Deliverable.nota`.
2. `LLMClient.generate_content` con el `schema.json` de la plantilla.
3. Valida con `jsonschema.Draft7Validator`; si falla, **un** reintento con
   `previous_error`. Si vuelve a fallar: `Deliverable` en `borrador` con `error` y
   sin preview (no lanza).
4. Copia la plantilla a `BUILDS_DIR/<lead>-<fecha>/`, escribe `content.json`,
   compila (`compile_fn`) y, solo para `landing`, sube el sitio a Cloudflare Pages
   con `noindex`. Bot y recepcionista guardan el JSON renderizado en `build_path`.

Nada se manda al cliente: todo termina en `borrador` con un link para Ulises.
Errores de compilación, de Cloudflare o falta de credenciales quedan en
`Deliverable.error` (no lanza). Lanza `LeadNotFound`, `BudgetExceeded` y
`ValueError` (kind `ninguno`), como pide el contrato.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

import httpx
import jsonschema
from django.conf import settings
from django.utils import timezone
from django.utils.text import slugify

from core.contracts import registry
from core.contracts.ports import BudgetExceeded, LeadNotFound
from core.contracts.types import Deliverable as DeliverableData
from core.contracts.types import BrandProfile, Interaction, InteractionKind, Lead, ServiceKind

from . import landing_html
from .landing_html import sin_tildes
from .compile import BuildError, default_compile
from .models import Deliverable
from .pages import PagesClient, PagesError

log = logging.getLogger(__name__)

COMPLETAR = "[COMPLETAR]"
PREVIEW_DAYS = 60
PROJECT_MAX_LEN = 58  # límite de Cloudflare Pages
BUILDABLE = (ServiceKind.LANDING, ServiceKind.BOT_WHATSAPP, ServiceKind.RECEPCIONISTA)
# Peor caso con Sonnet (sin contar un reintento de validación). Landing: ~0,25-0,50 en modo HTML
# (Sonnet con visión escribe la página entera); la plantilla gasta ~0,05.
ESTIMATES_USD = {
    ServiceKind.LANDING: Decimal("0.50"),
    ServiceKind.BOT_WHATSAPP: Decimal("0.04"),
    ServiceKind.RECEPCIONISTA: Decimal("0.04"),
}
COPY_IGNORE = shutil.ignore_patterns("node_modules", ".next", "out", "dist", "content.json")
# CSP de los previews de Pages: solo lo propio, Google Fonts y el mapa de Google; sin <base>,
# formularios ni objetos. La landing a medida (Sonnet, a partir del Instagram: texto de terceros)
# va sin JavaScript; el export estático de Next necesita sus scripts (también inline).
_CSP = (
    "default-src 'none'; img-src 'self' data: https:; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; "
    "frame-src https://www.google.com; base-uri 'none'; form-action 'none'; script-src "
)
CSP_PLANTILLA = _CSP + "'self' 'unsafe-inline'"
CSP_HTML = _CSP + "'none'"


def preview_headers(csp: str) -> str:
    """`_headers` de Pages para todo el preview: noindex, CSP y dos headers de seguridad."""
    return (
        "/*\n  X-Robots-Tag: noindex, nofollow\n"
        f"  Content-Security-Policy: {csp}\n"
        "  X-Content-Type-Options: nosniff\n  Referrer-Policy: no-referrer\n"
    )
ROBOTS_TXT = "User-agent: *\nDisallow: /\n"
_HEAD_RE = re.compile(r"<head(\s[^>]*)?>", re.IGNORECASE)

CompileFn = Callable[[ServiceKind, Path], Path]


# --- helpers puros ----------------------------------------------------------------


def builds_dir() -> Path:
    return Path(getattr(settings, "BUILDS_DIR", Path(settings.BASE_DIR) / "builds"))


def templates_dir() -> Path:
    return Path(getattr(settings, "FACTORY_TEMPLATES_DIR", Path(settings.BASE_DIR) / "templates_repo"))


def load_schema(kind: ServiceKind, base: Path | None = None) -> dict[str, Any]:
    path = (base or templates_dir()) / ServiceKind(kind).value / "schema.json"
    return json.loads(path.read_text(encoding="utf-8"))


def lead_context(lead: Lead, interactions: list[Interaction]) -> dict[str, Any]:
    """Ficha que ve la IA. Notas = historial sin los cambios de estado automáticos."""
    ctx: dict[str, Any] = {
        "nombre": lead.nombre,
        "rubro": lead.rubro,
        "localidad": lead.localidad,
        "direccion": lead.direccion,
        "telefono": lead.telefono,
        "web": lead.web,
        "web_check": dict(lead.web_check or {}),
        "rating": lead.rating,
        "cantidad_resenas": lead.user_rating_count,
        "notas": [i.text for i in interactions if i.kind != InteractionKind.ESTADO and i.text],
    }
    if lead.instagram:
        ctx["instagram"] = lead.instagram
    if lead.brand_profile:
        ctx["brand_profile"] = dict(lead.brand_profile)
    return ctx


HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
LOCAL_PHOTO = re.compile(r"^/fotos/[A-Za-z0-9._/-]+$")


def sanitize_landing(content: Any, ctx: dict[str, Any]) -> Any:
    """Red de seguridad sobre lo que devuelve la IA (5.F2); muta y devuelve `content`.

    - `galeria` con alguna foto que no sea `/fotos/...` local se descarta entera (la
      plantilla usa stock del rubro): el modelo no puede meter imágenes remotas.
    - Si el perfil trae ≥ 2 colores válidos, completa `colores.primario/secundario`
      faltantes o inválidos; nunca pisa un color válido elegido por el modelo.
    """
    if not isinstance(content, dict):
        return content
    galeria = content.get("galeria")
    if isinstance(galeria, list) and not all(
        isinstance(f, dict) and isinstance(f.get("src"), str) and LOCAL_PHOTO.match(f["src"])
        for f in galeria
    ):
        del content["galeria"]
    profile = ctx.get("brand_profile")
    paleta = profile.get("paleta") if isinstance(profile, dict) else None
    valid = [c for c in paleta if isinstance(c, str) and HEX_COLOR.match(c)] if isinstance(paleta, list) else []
    if len(valid) >= 2:
        colores = content.get("colores")
        if not isinstance(colores, dict):
            colores = content["colores"] = {}
        for key, color in zip(("primario", "secundario"), valid):
            actual = colores.get(key)
            if not (isinstance(actual, str) and HEX_COLOR.match(actual)):
                colores[key] = color
    return content


IG_MAX_PHOTOS = 6
IG_PHOTO_NAME = re.compile(r"^(\d+)\.([A-Za-z0-9]+)$")


def instagram_photo_files(lead: Lead) -> list[Path]:
    """Fotos de IG del lead a usar en la landing (6.F3), en orden de `fotos_utiles`.

    Cada índice se busca en los archivos guardados por su prefijo `NN` (índice original
    0-based); los que no existen se saltean. Vacío si el setting `LANDING_USAR_FOTOS_IG`
    está apagado, no hay `fotos_utiles` o el almacén falla (nunca lanza)."""
    if not getattr(settings, "LANDING_USAR_FOTOS_IG", True) or not lead.brand_profile:
        return []
    try:
        indices = BrandProfile.from_dict(dict(lead.brand_profile)).fotos_utiles
        if not indices:
            return []
        stored = [Path(p) for p in registry.get_instagram_photo_store().instagram_photos(lead.id)]
    except Exception as exc:  # perfil roto o almacén caído: se cae a stock
        log.warning("fotos de IG no disponibles para el lead %s: %s", lead.id, exc)
        return []
    by_index: dict[int, Path] = {}
    for path in stored:
        m = IG_PHOTO_NAME.match(path.name)
        if m and path.is_file():
            by_index.setdefault(int(m.group(1)), path)
    return [by_index[i] for i in indices if i in by_index][:IG_MAX_PHOTOS]


IG_USER_RE = re.compile(r"^[A-Za-z0-9._]{1,30}$")


def inject_instagram(content: dict[str, Any], lead: Lead) -> None:
    """Pone `content["instagram"]` desde `lead.instagram` (sin `@`, solo si cumple el pattern del schema).
    Lo decide el builder, nunca el modelo: si el lead no tiene uno válido, se borra lo que haya traído."""
    user = (lead.instagram or "").strip().lstrip("@")
    if IG_USER_RE.match(user):
        content["instagram"] = user
    else:
        content.pop("instagram", None)


def ig_galeria(lead: Lead, photos: list[Path]) -> list[dict[str, str]]:
    alt = f"Foto de {lead.nombre.strip()}"[:120] if (lead.nombre or "").strip() else "Foto del negocio"
    return [{"src": f"/fotos/ig/{p.name}", "alt": alt} for p in photos]


def json_path(parts) -> str:
    """`["servicios", 1, "descripcion"]` → `servicios[1].descripcion`."""
    out = ""
    for p in parts:
        out += f"[{p}]" if isinstance(p, int) else (f".{p}" if out else str(p))
    return out or "(raíz)"


def validation_errors(content: Any, schema: dict[str, Any], limit: int = 20) -> list[str]:
    validator = jsonschema.Draft7Validator(schema)
    errors = sorted(validator.iter_errors(content), key=lambda e: [str(p) for p in e.absolute_path])
    return [f"{json_path(e.absolute_path)}: {e.message}" for e in errors[:limit]]


def find_completar(value: Any, parts: tuple = ()) -> list[str]:
    """Rutas (`servicios[1].descripcion`) con `"[COMPLETAR]"`, en orden del documento."""
    if value == COMPLETAR:
        return [json_path(parts)]
    if isinstance(value, dict):
        return [p for k, v in value.items() for p in find_completar(v, (*parts, k))]
    if isinstance(value, list):
        return [p for i, v in enumerate(value) for p in find_completar(v, (*parts, i))]
    return []


def _why(exc: BaseException) -> str:
    if isinstance(exc, BudgetExceeded):
        return "sin presupuesto de Sonnet este mes"
    return f"falló la llamada al modelo ({type(exc).__name__}: {str(exc)[:200]})"


HORARIOS_RE = re.compile(r"horari|\babre\b|\babren\b|\d\s?(?:hs|h)\b|lunes|sabado|domingo", re.IGNORECASE)


def missing_lead_fields(lead: Lead, ctx: dict[str, Any]) -> list[str]:
    """Datos del comercio que la landing a medida no pudo mostrar por no tenerlos (`campos_completar`)."""
    missing = []
    if len(re.sub(r"\D", "", lead.telefono or "")) < 8:
        missing.append("whatsapp")
    if not (lead.direccion or "").strip():
        missing.append("direccion")
    if not any(HORARIOS_RE.search(sin_tildes(n)) for n in ctx.get("notas", [])):
        missing.append("horarios")
    return missing


def project_name(lead: Lead, deliverable_id: int) -> str:
    """`jv-<slug>-<lead>-<deliverable>`: minúsculas, dígitos y guiones, ≤ 58 caracteres.
    Un proyecto por `Deliverable`: el purge a los 60 días borra el proyecto entero."""
    suffix = f"-{lead.id}-{deliverable_id}"
    room = PROJECT_MAX_LEN - len("jv-") - len(suffix) - 1
    slug = re.sub(r"[^a-z0-9-]+", "-", slugify(lead.nombre or "")).strip("-")[:room].strip("-")
    return f"jv-{slug}{suffix}" if slug else f"jv{suffix}"


def add_noindex(site: Path, csp: str = CSP_PLANTILLA) -> None:
    """Los previews de Pages son públicos: `X-Robots-Tag` y la CSP (en `_headers`), `robots.txt`
    y `<meta name="robots" content="noindex">` en cada HTML."""
    headers = site / "_headers"
    previous = headers.read_text(encoding="utf-8") if headers.exists() else ""
    headers.write_text(preview_headers(csp) + ("\n" + previous if previous else ""), encoding="utf-8")
    (site / "robots.txt").write_text(ROBOTS_TXT, encoding="utf-8")
    meta = '<meta name="robots" content="noindex, nofollow">'
    for html in site.rglob("*.html"):
        text = html.read_text(encoding="utf-8")
        if meta in text:
            continue
        new, n = _HEAD_RE.subn(lambda m: m.group(0) + meta, text, count=1)
        if n:
            html.write_text(new, encoding="utf-8")


def remove_node_modules(build_dir: Path) -> None:
    """Borra `node_modules` de un build (pesa cientos de MB). Tolera que no exista."""
    target = build_dir / "node_modules"
    try:
        if target.is_symlink():
            target.unlink()
        else:
            shutil.rmtree(target, ignore_errors=True)
    except OSError as exc:
        log.warning("no se pudo borrar %s: %s", target, exc)


def purge_old_builds(now: datetime | None = None) -> int:
    """Borra de `BUILDS_DIR` las carpetas de build con más de `BUILDS_RETENTION_DAYS`
    (default: `PREVIEW_DAYS`) según su mtime. Solo hijos directos que sean carpetas reales:
    ignora archivos y symlinks, y nunca toca nada fuera de la raíz. Devuelve cuántas borró."""
    root = builds_dir()
    if not root.is_dir():
        return 0
    days = getattr(settings, "BUILDS_RETENTION_DAYS", PREVIEW_DAYS)
    limit = ((now or timezone.now()) - timedelta(days=days)).timestamp()
    real_root = root.resolve()
    count = 0
    for child in root.iterdir():
        try:
            if child.is_symlink() or not child.is_dir():
                continue
            if child.resolve().parent != real_root or child.stat().st_mtime >= limit:
                continue
            shutil.rmtree(child)
            count += 1
        except OSError as exc:
            log.warning("purge_old_builds: %s: %s", child, exc)
    log.info("purge_old_builds: %s carpetas borradas", count)
    return count


def cloudflare_credentials()-> tuple[str, str]:
    return (
        getattr(settings, "CLOUDFLARE_API_TOKEN", "") or "",
        getattr(settings, "CLOUDFLARE_ACCOUNT_ID", "") or "",
    )


def default_pages_factory() -> PagesClient | None:
    token, account = cloudflare_credentials()
    return PagesClient(token, account) if token and account else None


# --- builder ---------------------------------------------------------------------


class TemplateServiceBuilder:
    """`ServiceBuilder` real. Todo lo externo es inyectable (tests)."""

    def __init__(
        self,
        repo: Any = None,
        llm: Any = None,
        *,
        compile_fn: CompileFn | None = None,
        pages_factory: Callable[[], PagesClient | None] | None = None,
    ) -> None:
        self._repo = repo
        self._llm = llm
        self.compile_fn = compile_fn or default_compile
        self.pages_factory = pages_factory or default_pages_factory

    @property
    def repo(self):
        return self._repo or registry.get_lead_repository()

    @property
    def llm(self):
        return self._llm or registry.get_llm_client()

    # --- contrato ---------------------------------------------------------------

    def estimate_usd(self, kind: ServiceKind) -> Decimal:
        kind = ServiceKind(kind)
        if kind not in ESTIMATES_USD:
            raise ValueError(f"no se puede armar un servicio {kind.value!r}")
        return ESTIMATES_USD[kind]

    def build(self, kind: ServiceKind, lead_id: int) -> DeliverableData:
        kind = ServiceKind(kind)
        if kind not in BUILDABLE:
            raise ValueError(f"no se puede armar un servicio {kind.value!r}")
        repo = self.repo
        lead = repo.get(lead_id)
        if lead is None:
            raise LeadNotFound(lead_id)
        ctx = lead_context(lead, repo.interactions(lead_id))
        nota = ""
        if kind == ServiceKind.LANDING and getattr(settings, "LANDING_MODO", "html") == "html":
            done, nota = self._build_html(lead, ctx)
            if done is not None:
                return done
            # Respaldo: sigue el flujo de plantilla de siempre; el motivo queda en `Deliverable.nota`.
        schema = load_schema(kind)

        generated, errors = self._generate(kind, ctx, schema)  # BudgetExceeded sube
        photos: list[Path] = []
        if kind == ServiceKind.LANDING and not errors:
            inject_instagram(generated.content, lead)
            photos = instagram_photo_files(lead)
            if photos:
                generated.content["galeria"] = ig_galeria(lead, photos)
        row = Deliverable.objects.create(
            lead_id=lead.id,
            kind=kind.value,
            content=generated.content,
            pendientes=find_completar(generated.content),
            modelo=generated.model,
            modelo_economico=generated.economico,
            nota=nota,
        )
        if errors:
            row.error = "El contenido no validó contra schema.json (después de un reintento):\n- " + "\n- ".join(errors)
            row.save(update_fields=["error", "updated_at"])
            log.warning("deliverable %s: contenido inválido tras reintento", row.pk)
            return row.to_contract()

        build_dir: Path | None = None
        try:
            try:
                build_dir = self._prepare(kind, lead, generated.content, photos)
                row.build_path = str(build_dir)
                output = self.compile_fn(kind, build_dir)
            except (BuildError, OSError) as exc:
                row.error = f"No compiló la plantilla: {exc}"
                row.save(update_fields=["build_path", "error", "updated_at"])
                log.warning("deliverable %s: %s", row.pk, row.error)
                return row.to_contract()
            return self._finish(kind, lead, row, output)
        finally:
            if build_dir is not None:
                remove_node_modules(build_dir)

    def _finish(self, kind: ServiceKind, lead: Lead, row: Deliverable, output: Path) -> DeliverableData:
        if kind != ServiceKind.LANDING:
            # Bot y recepcionista no generan sitio: queda el JSON para importar/descargar.
            row.build_path = str(output)
            row.save(update_fields=["build_path", "updated_at"])
            return row.to_contract()

        add_noindex(output)
        row.build_path = str(output)
        self._publish(row, lead, output)
        return row.to_contract()

    # --- extra (fuera del contrato; ver propuesta en el reporte de 3.F4) ---------

    def get(self, deliverable_id: int) -> DeliverableData | None:
        row = Deliverable.objects.filter(pk=deliverable_id).first()
        return row.to_contract() if row else None

    # --- pasos --------------------------------------------------------------------

    def _generate(self, kind: ServiceKind, ctx: dict[str, Any], schema: dict[str, Any]):
        generated = self.llm.generate_content(kind, ctx, schema)
        if kind == ServiceKind.LANDING:
            sanitize_landing(generated.content, ctx)
        errors = validation_errors(generated.content, schema)
        if not errors:
            return generated, []
        log.info("generate_content %s inválido, reintento: %s", kind.value, errors)
        generated = self.llm.generate_content(kind, ctx, schema, previous_error="\n".join(errors))
        return generated, validation_errors(generated.content, schema)

    @staticmethod
    def _new_build_dir(lead: Lead) -> Path:
        stamp = timezone.localtime().strftime("%Y%m%d-%H%M%S")
        base = builds_dir()
        dest = base / f"{lead.id}-{stamp}"
        n = 1
        while dest.exists():
            n += 1
            dest = base / f"{lead.id}-{stamp}-{n}"
        base.mkdir(parents=True, exist_ok=True)
        return dest

    def _prepare(
        self, kind: ServiceKind, lead: Lead, content: dict[str, Any], photos: list[Path] | None = None
    ) -> Path:
        dest = self._new_build_dir(lead)
        shutil.copytree(templates_dir() / kind.value, dest, ignore=COPY_IGNORE)
        if photos:
            fotos_ig = dest / "public" / "fotos" / "ig"
            fotos_ig.mkdir(parents=True, exist_ok=True)
            for photo in photos:
                shutil.copyfile(photo, fotos_ig / photo.name)
        (dest / "content.json").write_text(
            json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return dest

    # --- modo HTML (8.F1) ----------------------------------------------------------

    def _html_photos(self, lead: Lead, rubro_key: str) -> list[tuple[str, Path]]:
        """`[(src, archivo)]`: fotos útiles de IG (`fotos/ig/NN.ext`) o, sin ellas, el juego de stock."""
        ig = instagram_photo_files(lead)
        if ig:
            return [(f"fotos/ig/{p.name}", p) for p in ig]
        manifest = landing_html.load_manifest()
        return landing_html.stock_photos(landing_html.resolve_juego(rubro_key, lead.rubro, manifest))

    def _build_html(self, lead: Lead, ctx: dict[str, Any]) -> tuple[DeliverableData | None, str]:
        """Landing a medida: Sonnet escribe `index.html`. Devuelve `(Deliverable, "")` o `(None, motivo)`
        para que `build` caiga a la plantilla. Nunca lanza por fallas del modelo o del disco."""
        try:
            manifest = landing_html.load_manifest()
            rubro_key = landing_html.resolve_rubro(lead.rubro, manifest)
            photos = self._html_photos(lead, rubro_key)
            fotos = [(src, path.read_bytes()) for src, path in photos]
            tema = landing_html.resolve_tema(lead.brand_profile, rubro_key, manifest)
            referencias = landing_html.reference_images(tema, rubro_key)
        except (OSError, ValueError, KeyError) as exc:
            return None, f"Landing a medida: no se pudieron preparar fotos/referencias ({exc}); se armó con la plantilla."

        srcs = [src for src, _ in photos]
        has_whatsapp = len(re.sub(r"\D", "", lead.telefono or "")) >= 8
        previous_error: str | None = None
        html = ""
        errors: list[str] = []
        for attempt in (1, 2):
            try:
                generated = self.llm.generate_landing_html(ctx, fotos, referencias, previous_error=previous_error)
            except Exception as exc:  # BudgetExceeded, error del SDK, red: todo cae a la plantilla
                log.warning("landing html lead %s intento %s: %s: %s", lead.id, attempt, type(exc).__name__, exc)
                return None, f"Landing a medida: {_why(exc)}; se armó con la plantilla."
            html, errors = landing_html.validate_landing_html(
                generated.html, srcs, has_direccion=bool((lead.direccion or "").strip()), has_whatsapp=has_whatsapp
            )
            if not errors:
                break
            log.info("landing html lead %s intento %s inválido: %s", lead.id, attempt, errors)
            previous_error = "\n".join(f"- {e}" for e in errors)
        if errors:
            return None, (
                "Landing a medida: el HTML no validó después de un reintento; se armó con la plantilla.\n- "
                + "\n- ".join(errors[:10])
            )

        used = [(src, path) for src, path in photos if src in html]
        dest = self._new_build_dir(lead)
        site = dest / "out"
        try:
            site.mkdir(parents=True)
            (site / "index.html").write_text(html, encoding="utf-8")
            for src, path in used:
                target = site / src
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
        except OSError as exc:
            shutil.rmtree(dest, ignore_errors=True)
            return None, f"Landing a medida: no se pudo escribir el build ({exc}); se armó con la plantilla."

        add_noindex(site, csp=CSP_HTML)  # _headers, robots.txt y meta (el tamaño final es el de lo publicado)
        row = Deliverable.objects.create(
            lead_id=lead.id,
            kind=ServiceKind.LANDING.value,
            content={"modo": "html", "bytes": (site / "index.html").stat().st_size, "fotos": [src for src, _ in used]},
            pendientes=missing_lead_fields(lead, ctx),
            modelo=generated.model,
            modelo_economico=False,
        )
        row.build_path = str(site)
        self._publish(row, lead, site)
        return row.to_contract(), ""

    def _publish(self, row: Deliverable, lead: Lead, site: Path) -> None:
        pages = self.pages_factory()
        if pages is None:
            row.error = (
                "Build local listo, pero no se subió el preview: faltan CLOUDFLARE_API_TOKEN "
                f"y/o CLOUDFLARE_ACCOUNT_ID en .env. Sitio en {site}"
            )
            row.save(update_fields=["build_path", "error", "updated_at"])
            return
        name = project_name(lead, row.pk)
        try:
            project = pages.ensure_project(name) or {}
            row.pages_project = name
            deployment = pages.deploy(name, site) or {}
            # Primero la URL del proyecto: la del deploy (`<hash>.<proyecto>`) da error SSL
            # los primeros minutos de un proyecto nuevo.
            url = (f"https://{project['subdomain']}" if project.get("subdomain") else "") or deployment.get("url") or ""
            if not url.startswith("https://"):
                raise PagesError(f"el deployment no devolvió una URL https: {url!r}")
            row.preview_url = url
        except (PagesError, httpx.HTTPError, KeyError, TypeError) as exc:
            row.error = f"No se pudo subir el preview a Cloudflare Pages: {exc}"
            log.warning("deliverable %s: %s", row.pk, row.error)
        finally:
            close = getattr(pages, "close", None)
            if close:
                close()
        row.save(update_fields=["build_path", "pages_project", "preview_url", "error", "updated_at"])


# --- purge -----------------------------------------------------------------------


def purge_old_previews(
    now: datetime | None = None, pages_factory: Callable[[], PagesClient | None] | None = None
) -> int:
    """Borra de Cloudflare Pages los proyectos de previews con más de 60 días y marca el
    `Deliverable` (`preview_url` vacío, `preview_borrado_at`). Devuelve cuántos borró."""
    now = now or timezone.now()
    limit = now - timedelta(days=PREVIEW_DAYS)
    qs = Deliverable.objects.filter(created_at__lt=limit, preview_borrado_at__isnull=True).exclude(pages_project="")
    if not qs.exists():
        return 0
    pages = (pages_factory or default_pages_factory)()
    if pages is None:
        log.warning("purge_old_previews: sin credenciales de Cloudflare, no se borró nada")
        return 0
    count = 0
    try:
        for row in qs:
            try:
                pages.delete_project(row.pages_project)
            except (PagesError, httpx.HTTPError) as exc:
                log.warning("purge_old_previews: %s: %s", row.pages_project, exc)
                continue
            row.preview_url = ""
            row.preview_borrado_at = now
            row.save(update_fields=["preview_url", "preview_borrado_at", "updated_at"])
            count += 1
    finally:
        close = getattr(pages, "close", None)
        if close:
            close()
    log.info("purge_old_previews: %s previews borrados", count)
    return count
