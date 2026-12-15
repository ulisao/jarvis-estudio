"""Implementaciones en memoria de cada puerto, para tests y para programar sin
esperar a otros agentes. Estado inspeccionable (`FakeNotifier.sent`, etc.).

Python puro: no importa Django.
"""

from __future__ import annotations

import copy
import itertools
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .ports import (
    BatchNotReady,
    BudgetExceeded,
    InstagramNotFound,
    InstagramPrivate,
    LeadNotFound,
    ModelAlias,
    RenderError,
    normalize_instagram_username,
)
from .types import (
    AVISO_PLAN_TRUNCADO,
    BrandProfile,
    ButtonRows,
    GuionPieza,
    IdeasPropuestas,
    InstagramProfile,
    Interaction,
    InteractionKind,
    Item,
    Lead,
    LeadScore,
    LeadSource,
    LeadStatus,
    MediaItem,
    PlaceData,
    SentMessage,
    ServiceKind,
    WorkPlan,
    chunk_media,
    ensure_aware,
    normalize_phone,
    utcnow,
)

CORDOBA = ZoneInfo("America/Argentina/Cordoba")


def _score_key(lead: Lead) -> tuple:
    return (lead.score is None, -(lead.score or 0), lead.id)


# --- LeadRepository -------------------------------------------------------------


class FakeLeadRepository:
    """`LeadRepository` en memoria. Devuelve copias: mutar un Lead no cambia el repo."""

    def __init__(self, now: datetime | None = None) -> None:
        self.leads: dict[int, Lead] = {}
        self._interactions: list[Interaction] = []
        self._ids = itertools.count(1)
        self._interaction_ids = itertools.count(1)
        self._now = ensure_aware(now, "now")

    def now(self) -> datetime:
        return self._now or utcnow()

    def _get(self, lead_id: int) -> Lead:
        try:
            return self.leads[lead_id]
        except KeyError:
            raise LeadNotFound(lead_id) from None

    def _touch(self, lead: Lead) -> Lead:
        lead.updated_at = self.now()
        return copy.deepcopy(lead)

    def upsert_from_place(self, place: PlaceData) -> Lead:
        now = self.now()
        data = dict(
            nombre=place.nombre,
            direccion=place.direccion,
            telefono=place.telefono,
            web=place.web,
            rating=place.rating,
            user_rating_count=place.user_rating_count,
            types=list(place.types),
            refreshed_at=now,
        )
        for lead in self.leads.values():
            if lead.place_id == place.place_id:
                web_anterior = lead.web
                for key, value in data.items():
                    setattr(lead, key, value)
                lead.rubro = place.rubro or lead.rubro
                lead.localidad = place.localidad or lead.localidad
                lead.web = place.web or web_anterior
                return self._touch(lead)
        lead = Lead(
            id=next(self._ids),
            place_id=place.place_id,
            rubro=place.rubro,
            localidad=place.localidad,
            source=LeadSource.PLACES,
            created_at=now,
            **data,
        )
        self.leads[lead.id] = lead
        return self._touch(lead)

    def create_manual(
        self,
        nombre: str,
        telefono: str = "",
        *,
        rubro: str = "",
        localidad: str = "",
        status: LeadStatus = LeadStatus.CONTACTAR,
        source: LeadSource = LeadSource.MANUAL,
    ) -> Lead:
        lead = Lead(
            id=next(self._ids),
            nombre=nombre,
            telefono=telefono,
            rubro=rubro,
            localidad=localidad,
            status=LeadStatus(status),
            source=LeadSource(source),
            created_at=self.now(),
        )
        self.leads[lead.id] = lead
        return self._touch(lead)

    def get(self, lead_id: int) -> Lead | None:
        lead = self.leads.get(lead_id)
        return copy.deepcopy(lead) if lead else None

    def pending_for_brief(self, n: int, now: datetime | None = None) -> list[Lead]:
        now = ensure_aware(now, "now") or self.now()
        pool = [
            lead
            for lead in self.leads.values()
            if lead.status == LeadStatus.SUGERIDO
            or (
                lead.status == LeadStatus.MAS_TARDE
                and lead.next_action_at is not None
                and lead.next_action_at <= now
            )
        ]
        return [copy.deepcopy(lead) for lead in sorted(pool, key=_score_key)[:n]]

    def set_status(
        self, lead_id: int, status: LeadStatus, next_action_at: datetime | None = None
    ) -> Lead:
        lead = self._get(lead_id)
        lead.status = LeadStatus(status)
        lead.next_action_at = ensure_aware(next_action_at, "next_action_at")
        return self._touch(lead)

    def save_score(self, lead_id: int, score: LeadScore) -> Lead:
        lead = self._get(lead_id)
        lead.score = score.score
        lead.motivo = score.motivo
        lead.servicio_sugerido = ServiceKind(score.servicio_sugerido)
        return self._touch(lead)

    def list_by_status(self, status: LeadStatus) -> list[Lead]:
        pool = [lead for lead in self.leads.values() if lead.status == LeadStatus(status)]
        pool.sort(
            key=lambda lead: (
                lead.next_action_at is None,
                lead.next_action_at.timestamp() if lead.next_action_at else 0.0,
                *_score_key(lead),
            )
        )
        return [copy.deepcopy(lead) for lead in pool]

    def search(self, text: str) -> list[Lead]:
        needle = text.strip().casefold()
        if not needle:
            return []
        pool = [lead for lead in self.leads.values() if needle in lead.nombre.casefold()]
        return [copy.deepcopy(lead) for lead in sorted(pool, key=_score_key)]

    def find_by_phone(self, phone: str) -> Lead | None:
        target = normalize_phone(phone)
        if not target:
            return None
        for lead in sorted(self.leads.values(), key=lambda lead: lead.id):
            if normalize_phone(lead.telefono) == target:
                return copy.deepcopy(lead)
        return None

    def stale(self, days: int, now: datetime | None = None) -> list[Lead]:
        now = ensure_aware(now, "now") or self.now()
        limit = now - timedelta(days=days)
        pool = [
            lead
            for lead in self.leads.values()
            if lead.place_id and (lead.refreshed_at is None or lead.refreshed_at < limit)
        ]
        return [copy.deepcopy(lead) for lead in sorted(pool, key=lambda lead: lead.id)]

    def add_interaction(
        self, lead_id: int, kind: InteractionKind, text: str, **extra: Any
    ) -> Interaction:
        self._get(lead_id)
        interaction = Interaction(
            id=next(self._interaction_ids),
            lead_id=lead_id,
            kind=InteractionKind(kind),
            text=text,
            created_at=self.now(),
            extra=dict(extra),
        )
        self._interactions.append(interaction)
        return copy.deepcopy(interaction)

    def interactions(self, lead_id: int) -> list[Interaction]:
        return [copy.deepcopy(i) for i in self._interactions if i.lead_id == lead_id]

    def set_instagram(self, lead_id: int, usuario: str) -> Lead:
        lead = self._get(lead_id)
        lead.instagram = normalize_instagram_username(usuario)
        return self._touch(lead)

    def save_brand_profile(self, lead_id: int, perfil: BrandProfile) -> Lead:
        lead = self._get(lead_id)
        lead.brand_profile = perfil.to_dict()
        return self._touch(lead)


# --- LLMClient ------------------------------------------------------------------


def default_score(lead: Lead) -> LeadScore:
    """Heurística determinística del fake: sin web puntúa alto, con web moderna bajo."""
    check = lead.web_check or {}
    if not lead.web or check.get("exists") is False or check.get("social_profile"):
        return LeadScore(lead.id, 85, "No tiene web propia", ServiceKind.LANDING)
    if check.get("status") not in (None, 200) or check.get("https") is False:
        return LeadScore(lead.id, 70, "Web rota o sin HTTPS", ServiceKind.LANDING)
    if check.get("whatsapp_link", check.get("whatsapp")) is False:
        return LeadScore(lead.id, 50, "Web sin WhatsApp", ServiceKind.BOT_WHATSAPP)
    return LeadScore(lead.id, 20, "Web moderna", ServiceKind.NINGUNO)


class FakeLLMClient:
    """`LLMClient` en memoria, sin red.

    - `scores`: `{lead_id: LeadScore}` para forzar resultados; si no, `default_score`.
    - `pending_polls`: cuántas veces `collect_batch` lanza `BatchNotReady` antes de
      devolver resultados.
    - `responses`: cola de textos para `complete` (si está vacía, un eco).
    - `budget_exceeded=True` hace que todo lance `BudgetExceeded`;
      `sonnet_blocked=True` hace que `sonnet` caiga a `haiku`.
    - `work_plans`: `WorkPlan` para `generate_work_plan`, en orden (el último se repite); si
      está vacía, un plan mínimo con título `Plan — <negocio o nombre> — <necesidad>`.
      `work_plan_budget_exceeded=True` lanza `BudgetExceeded` solo en esa llamada.
      `work_plan_truncado=True` hace que el plan por defecto salga `truncado=True` y con el
      aviso de corte al final (9.I2); los `work_plans` explícitos se devuelven tal cual.
    - `calls` registra cada llamada: `(metodo, kwargs)`.
    """

    def __init__(
        self,
        scores: dict[int, LeadScore] | None = None,
        responses: list[str] | None = None,
        pending_polls: int = 0,
        budget_exceeded: bool = False,
        sonnet_blocked: bool = False,
        work_plans: list[WorkPlan] | None = None,
        work_plan_budget_exceeded: bool = False,
        work_plan_truncado: bool = False,
        guiones: list[dict[str, Any]] | None = None,
        guion_usd: float = 0.0,
        guion_budget_exceeded: bool = False,
        ideas: list[dict[str, Any]] | None = None,
        ideas_usd: float = 0.0,
        ideas_budget_exceeded: bool = False,
        extracciones: dict[str, list[dict[str, Any] | None]] | None = None,
        extraer_usd: float = 0.0,
    ) -> None:
        # `extraer`: cola de respuestas por nombre de tool (el último se repite); sin cola, None.
        self.extracciones = {k: list(v) for k, v in (extracciones or {}).items()}
        self.extraer_usd = extraer_usd
        self.ideas = list(ideas or [])
        self.ideas_usd = ideas_usd
        self.ideas_budget_exceeded = ideas_budget_exceeded
        self.guiones = list(guiones or [])
        self.guion_usd = guion_usd
        self.guion_budget_exceeded = guion_budget_exceeded
        self.work_plan_truncado = work_plan_truncado
        self.work_plans = list(work_plans or [])
        self.work_plan_budget_exceeded = work_plan_budget_exceeded
        self.scores = dict(scores or {})
        self.responses = list(responses or [])
        self.pending_polls = pending_polls
        self.budget_exceeded = budget_exceeded
        self.sonnet_blocked = sonnet_blocked
        self.batches: dict[str, list[Lead]] = {}
        self._polls: dict[str, int] = {}
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self._batch_ids = itertools.count(1)

    def _check_budget(self) -> None:
        if self.budget_exceeded:
            raise BudgetExceeded("fake: presupuesto agotado")

    def _model(self, model: ModelAlias) -> ModelAlias:
        return "haiku" if model == "sonnet" and self.sonnet_blocked else model

    def score_leads_batch(self, leads: list[Lead]) -> str:
        self._check_budget()
        batch_id = f"fake-batch-{next(self._batch_ids)}"
        self.batches[batch_id] = copy.deepcopy(list(leads))
        self._polls[batch_id] = 0
        self.calls.append(("score_leads_batch", {"batch_id": batch_id, "n": len(leads)}))
        return batch_id

    def collect_batch(self, batch_id: str) -> list[LeadScore]:
        if batch_id not in self.batches:
            raise KeyError(batch_id)
        self.calls.append(("collect_batch", {"batch_id": batch_id}))
        if self._polls[batch_id] < self.pending_polls:
            self._polls[batch_id] += 1
            raise BatchNotReady(batch_id)
        return [self.scores.get(lead.id) or default_score(lead) for lead in self.batches[batch_id]]

    def complete(
        self,
        prompt: str,
        model: ModelAlias = "haiku",
        max_tokens: int = 1024,
        system: str | None = None,
    ) -> str:
        self._check_budget()
        used = self._model(model)
        self.calls.append(
            ("complete", {"prompt": prompt, "model": used, "max_tokens": max_tokens, "system": system})
        )
        if self.responses:
            return self.responses.pop(0)
        return f"fake:{used}:{prompt[:40]}"

    def generate_guion(
        self,
        pieza: dict[str, Any],
        contexto: dict[str, Any],
        *,
        feedback: str | None = None,
        previous_error: str | None = None,
    ) -> GuionPieza:
        self._check_budget()
        if self.guion_budget_exceeded:
            raise BudgetExceeded("fake: presupuesto de Sonnet agotado")
        self.calls.append((
            "generate_guion",
            {
                "pieza": copy.deepcopy(pieza),
                "contexto": copy.deepcopy(contexto),
                "feedback": feedback,
                "previous_error": previous_error,
                "model": "sonnet",
            },
        ))
        if self.guiones:
            data = self.guiones.pop(0) if len(self.guiones) > 1 else self.guiones[0]
        else:
            data = minimal_guion()
        return GuionPieza(data=copy.deepcopy(data), model="sonnet", usd=self.guion_usd)

    def proponer_ideas(self, contexto: dict[str, Any], *, cantidad: int = 5) -> IdeasPropuestas:
        self._check_budget()
        if self.ideas_budget_exceeded:
            raise BudgetExceeded("fake: presupuesto de Haiku agotado")
        self.calls.append((
            "proponer_ideas",
            {"contexto": copy.deepcopy(contexto), "cantidad": cantidad, "model": "haiku"},
        ))
        ideas = self.ideas if self.ideas else minimal_ideas(cantidad)
        return IdeasPropuestas(ideas=copy.deepcopy(ideas), model="haiku", usd=self.ideas_usd)

    def extraer(
        self,
        system: str,
        user: str,
        tool: dict[str, Any],
        *,
        model: ModelAlias = "haiku",
        max_tokens: int = 1024,
        concepto: str = "extraer",
        imagenes: list[tuple[str, bytes]] | None = None,
    ) -> tuple[dict[str, Any] | None, float]:
        self._check_budget()
        nombre = tool.get("name", "")
        self.calls.append((
            "extraer",
            {"system": system, "user": user, "tool": nombre, "model": self._model(model),
             "max_tokens": max_tokens, "concepto": concepto, "imagenes": [mt for mt, _ in imagenes or []]},
        ))
        cola = self.extracciones.get(nombre) or []
        data = (cola.pop(0) if len(cola) > 1 else cola[0]) if cola else None
        return copy.deepcopy(data), self.extraer_usd

    def generate_work_plan(self, consulta: dict[str, Any]) -> WorkPlan:
        self._check_budget()
        if self.work_plan_budget_exceeded:
            raise BudgetExceeded("fake: presupuesto de Sonnet agotado")
        self.calls.append(("generate_work_plan", {"consulta": copy.deepcopy(consulta), "model": "sonnet"}))
        if self.work_plans:
            return self.work_plans.pop(0) if len(self.work_plans) > 1 else self.work_plans[0]
        quien = str(consulta.get("negocio") or consulta.get("nombre") or "consulta")
        necesidad = str(consulta.get("necesidad") or "otra")
        markdown = f"# Plan\n\n## Resumen de la consulta\n\n{quien} ({necesidad}).\n"
        if self.work_plan_truncado:
            markdown += f"\n{AVISO_PLAN_TRUNCADO}"
        return WorkPlan(
            markdown=markdown,
            titulo=f"Plan — {quien} — {necesidad}",
            model="sonnet",
            usd=0.0,
            truncado=self.work_plan_truncado,
        )


# --- Notifier -------------------------------------------------------------------


class FakeNotifier:
    """`Notifier` que guarda todo en `sent` (lista de `SentMessage`)."""

    def __init__(self) -> None:
        self.sent: list[SentMessage] = []
        self._ids = itertools.count(1)

    def send(self, text: str, buttons: ButtonRows | None = None) -> SentMessage:
        msg = SentMessage(next(self._ids), text, copy.deepcopy(buttons))
        self.sent.append(msg)
        return msg

    def send_media(self, items: list[MediaItem]) -> list[SentMessage]:
        enviados = [SentMessage(next(self._ids), "", None, list(grupo)) for grupo in chunk_media(items)]
        self.sent.extend(enviados)
        return enviados

    @property
    def last(self) -> SentMessage | None:
        return self.sent[-1] if self.sent else None


# --- CalendarPort ---------------------------------------------------------------


class FakeCalendar:
    """`CalendarPort` con franja fija (por defecto lun–vie 18–21 h, Córdoba).

    Un horario está disponible si cae en la franja y no pisa un evento creado.
    `events` es la lista de `(id, title, start, minutes)`.
    """

    def __init__(
        self,
        weekdays: tuple[int, ...] = (0, 1, 2, 3, 4),
        start: time = time(18, 0),
        end: time = time(21, 0),
        tz: ZoneInfo = CORDOBA,
    ) -> None:
        self.weekdays = weekdays
        self.start = start
        self.end = end
        self.tz = tz
        self.events: list[tuple[str, str, datetime, int]] = []
        self._ids = itertools.count(1)

    def is_available(self, dt: datetime) -> bool:
        local = ensure_aware(dt, "dt").astimezone(self.tz)
        if local.weekday() not in self.weekdays or not self.start <= local.time() < self.end:
            return False
        return not any(start <= dt < start + timedelta(minutes=m) for _, _, start, m in self.events)

    def create_event(self, title: str, start: datetime, minutes: int = 30) -> str:
        ensure_aware(start, "start")
        event_id = f"fake-event-{next(self._ids)}"
        self.events.append((event_id, title, start, minutes))
        return event_id


# --- PersonalContext + PersonalWriter -------------------------------------------


class FakePersonalContext:
    """`PersonalContext` y `PersonalWriter` sobre la lista `items`.

    `today_items` usa el día local (Córdoba) de `now`; `add_item` agrega a `items`
    (y a `created`, para verificar qué se escribió).
    """

    def __init__(self, items: list[Item] | None = None, now: datetime | None = None, tz: ZoneInfo = CORDOBA) -> None:
        self.items: list[Item] = list(items or [])
        self.created: list[Item] = []
        self._now = ensure_aware(now, "now")
        self.tz = tz
        self._ids = itertools.count(1)

    def now(self) -> datetime:
        return self._now or utcnow()

    def _dated(self) -> list[Item]:
        return sorted((i for i in self.items if i.fecha is not None), key=lambda i: i.fecha)

    def today_items(self) -> list[Item]:
        today = self.now().astimezone(self.tz).date()
        return [copy.deepcopy(i) for i in self._dated() if i.fecha.astimezone(self.tz).date() == today]

    def week_deadlines(self) -> list[Item]:
        # De mañana a hoy+7 inclusive: lo de hoy va en `today_items()`.
        today = datetime.combine(self.now().astimezone(self.tz).date(), time(0), self.tz)
        start, end = today + timedelta(days=1), today + timedelta(days=8)
        return [copy.deepcopy(i) for i in self._dated() if start <= i.fecha < end]

    def add_item(
        self, base: str, titulo: str, fecha: datetime | None = None, notas: str | None = None
    ) -> Item:
        item = Item(
            titulo=titulo,
            base=base,
            fecha=ensure_aware(fecha, "fecha"),
            notas=notas or "",
            id=f"fake-page-{next(self._ids)}",
        )
        self.items.append(item)
        self.created.append(item)
        return copy.deepcopy(item)


# --- InstagramSource ------------------------------------------------------------


class FakeInstagramSource:
    """`InstagramSource` en memoria, sin red.

    - `profiles`: `{usuario: InstagramProfile}` (claves ya normalizadas).
    - `private`: usuarios privados (`InstagramPrivate`); lo que no está en `profiles`
      ni en `private` lanza `InstagramNotFound`.
    - `budget_exceeded=True` hace que todo lance `BudgetExceeded`.
    - `calls` registra cada llamada: `(metodo, kwargs)`.
    - `download_images` devuelve `b"fake-image:<url>"` por post, hasta `max_images`.
    """

    def __init__(
        self,
        profiles: dict[str, InstagramProfile] | None = None,
        private: set[str] | None = None,
        budget_exceeded: bool = False,
    ) -> None:
        self.profiles = dict(profiles or {})
        self.private = {normalize_instagram_username(u) for u in (private or set())}
        self.budget_exceeded = budget_exceeded
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def _check_budget(self) -> None:
        if self.budget_exceeded:
            raise BudgetExceeded("fake: presupuesto de apify agotado")

    def fetch(self, usuario: str) -> InstagramProfile:
        user = normalize_instagram_username(usuario)
        self.calls.append(("fetch", {"usuario": user}))
        self._check_budget()
        if user in self.private:
            raise InstagramPrivate(user)
        if user not in self.profiles:
            raise InstagramNotFound(user)
        return copy.deepcopy(self.profiles[user])

    def download_images(self, profile: InstagramProfile, max_images: int = 9) -> list[bytes]:
        self.calls.append(("download_images", {"usuario": profile.usuario, "max_images": max_images}))
        self._check_budget()
        return [f"fake-image:{p.imagen_url}".encode() for p in profile.posts[: max(0, max_images)]]


# --- InstagramPhotoStore ----------------------------------------------------------


class FakeInstagramPhotoStore:
    """`InstagramPhotoStore` en memoria. Rutas relativas `instagram/<lead_id>/<n>.jpg`;
    las absolutas cuelgan de `root` (por defecto `/fake-media`)."""

    def __init__(self, root: str = "/fake-media") -> None:
        self.root = root.rstrip("/")
        self.photos: dict[int, list[bytes]] = {}

    def save_instagram_photos(self, lead_id: int, images: list[bytes]) -> list[str]:
        self.photos[lead_id] = [bytes(b) for b in images]
        return [f"instagram/{lead_id}/{i}.jpg" for i in range(len(images))]

    def instagram_photos(self, lead_id: int) -> list[str]:
        n = len(self.photos.get(lead_id, []))
        return [f"{self.root}/instagram/{lead_id}/{i}.jpg" for i in range(n)]


# --- WorkPlanWriter ---------------------------------------------------------------


def minimal_guion() -> dict[str, Any]:
    """Guion válido mínimo (carrusel de 3 escenas) que pasa `core.contracts.guion.validar_guion`."""
    return {
        "version": 1,
        "formato": "carrusel",
        "es_demo": False,
        "escenas": [
            {"componente": "portada", "etiqueta": "Estudio Baretta", "titulo": "Una web simple"},
            {"componente": "placa", "titulo": "Lo esencial", "texto": "Un lugar claro donde mostrar lo que hacés."},
            {"componente": "cierre", "cta": "Escribinos."},
        ],
    }


def minimal_ideas(cantidad: int = 5) -> list[dict[str, Any]]:
    """`cantidad` ideas válidas y distintas (pasan `core.contracts.ideas.validar_idea`)."""
    pilares = ("educacion", "demostracion", "persona", "confianza")
    formatos = ("carrusel", "historia")
    objetivos = ("utilidad", "descubrimiento", "confianza", "negocio")
    return [
        {
            "idea": f"Idea de prueba {i + 1}",
            "pilar": pilares[i % 4],
            "formato": formatos[i % 2],
            "objetivo": objetivos[i % 4],
            "tema": f"tema-{i + 1}",
            "por_que": "explorar: tema todavía no usado" if i % 2 else "explotar: lo que mejor rinde",
        }
        for i in range(max(0, cantidad))
    ]


class FakePiezaRenderer:
    """`PiezaRenderer` en memoria: escribe archivos vacíos en `<media_root>/<destino>/` (`reel.mp4`
    o `01.png`..`NN.png`) y devuelve sus rutas relativas. `fail=True` lanza `RenderError`.
    `media_root` por defecto: `settings.MEDIA_ROOT`. `calls` guarda `(guion, destino)`."""

    def __init__(self, media_root: Any = None, fail: bool = False) -> None:
        self.media_root = media_root
        self.fail = fail
        self.calls: list[tuple[dict[str, Any], str]] = []

    def _root(self) -> Path:
        if self.media_root is not None:
            return Path(self.media_root)
        from django.conf import settings

        return Path(settings.MEDIA_ROOT)

    def render(self, guion: dict[str, Any], destino: str) -> list[str]:
        self.calls.append((copy.deepcopy(guion), destino))
        if self.fail:
            raise RenderError("fake: el render falló")
        if guion.get("formato") == "reel":
            nombres = ["reel.mp4"]
        else:
            nombres = [f"{i:02d}.png" for i in range(1, len(guion.get("escenas") or []) + 1)]
        carpeta = self._root() / destino
        carpeta.mkdir(parents=True, exist_ok=True)
        rutas = []
        for nombre in nombres:
            (carpeta / nombre).write_bytes(b"")
            rutas.append(f"{destino.strip('/')}/{nombre}")
        return rutas


class FakeWorkPlanWriter:
    """`WorkPlanWriter` en memoria: guarda lo publicado en `published`
    (`{"titulo", "markdown", "propiedades"}`) y devuelve `https://notion.so/fake-<n>`."""

    def __init__(self) -> None:
        self.published: list[dict[str, Any]] = []

    def publish(self, titulo: str, markdown: str, *, propiedades: dict[str, Any] | None = None) -> str:
        self.published.append({"titulo": titulo, "markdown": markdown, "propiedades": propiedades})
        return f"https://notion.so/fake-{len(self.published)}"
