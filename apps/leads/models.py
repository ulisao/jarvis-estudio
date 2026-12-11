"""Modelos del CRM (1.D1): `Lead` e `Interaction`. `SearchTarget` (1.D2).

Los campos salen de las dataclasses de `core.contracts.types`. Nadie fuera de
`apps.leads` lee estos modelos: el resto usa `LeadRepository`, que devuelve
dataclasses (`to_contract()`).
"""

from __future__ import annotations

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from core.contracts import types as ct


def _choices(enum) -> list[tuple[str, str]]:
    return [(member.value, member.value.replace("_", " ").capitalize()) for member in enum]


class Lead(models.Model):
    """Un comercio en el CRM. `place_id` es único pero puede ser nulo (manual/voz)."""

    class IGEstado(models.TextChoices):
        """Instagram automático (leads-ig). `instagram` se guarda con confirmado y con dudoso."""

        PENDIENTE = "", "Sin buscar"
        CONFIRMADO = "confirmado", "Confirmado"
        DUDOSO = "dudoso", "Dudoso"
        NO_ENCONTRADO = "no_encontrado", "No encontrado"

    nombre = models.CharField(max_length=255)
    status = models.CharField(
        "estado", max_length=20, choices=_choices(ct.LeadStatus), default=ct.LeadStatus.NUEVO.value
    )
    place_id = models.CharField(max_length=255, null=True, blank=True, unique=True)
    rubro = models.CharField(max_length=120, blank=True, default="")
    localidad = models.CharField(max_length=120, blank=True, default="")
    direccion = models.CharField("dirección", max_length=500, blank=True, default="")
    telefono = models.CharField("teléfono", max_length=50, blank=True, default="")
    telefono_normalizado = models.CharField(max_length=20, blank=True, default="", editable=False)
    web = models.CharField(max_length=500, blank=True, default="")
    rating = models.FloatField(null=True, blank=True)
    user_rating_count = models.PositiveIntegerField("cantidad de reseñas", null=True, blank=True)
    types = models.JSONField("tipos (Places)", default=list, blank=True)
    web_check = models.JSONField("chequeo de web", default=dict, blank=True)
    instagram = models.CharField("Instagram", max_length=30, blank=True, default="", db_index=True)
    instagram_estado = models.CharField(
        "estado del Instagram", max_length=15, blank=True, default="", choices=IGEstado.choices
    )
    # Lo que se vio del perfil (nombre, bio, web, fotos guardadas, fuente, puntaje): `ig_enriquecer`.
    instagram_perfil = models.JSONField("perfil de Instagram", default=dict, blank=True)
    brand_profile = models.JSONField("perfil de marca (IA)", default=dict, blank=True)
    # 13.D2: investigación de los mejores leads (`apps.leads.demos`) y demo armada para la visita.
    dossier = models.JSONField("dossier (IA)", default=dict, blank=True)
    demo = models.JSONField("demo", default=dict, blank=True)
    score = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(0), MaxValueValidator(100)]
    )
    motivo = models.TextField(blank=True, default="")
    servicio_sugerido = models.CharField(
        max_length=20, choices=_choices(ct.ServiceKind), null=True, blank=True
    )
    next_action_at = models.DateTimeField("próxima acción", null=True, blank=True)
    # Cómo terminó la visita/contacto (apps/leads/resultados.py): lo carga Ulises con un botón.
    resultado = models.CharField(max_length=12, blank=True, default="")
    resultado_motivo = models.CharField("motivo del resultado", max_length=300, blank=True, default="")
    resultado_en = models.DateTimeField(null=True, blank=True)
    # Aprendizaje (apps/leads/aprender.py): por qué lo descartó Ulises y el puntaje crudo de la IA
    # (`score` = `score_ia` + los ajustes de las reglas que él confirmó).
    descarte_motivo = models.CharField("motivo del descarte", max_length=300, blank=True, default="")
    descartado_en = models.DateTimeField("descartado por Ulises", null=True, blank=True)
    score_ia = models.PositiveSmallIntegerField("puntaje de la IA", null=True, blank=True)
    source = models.CharField(
        "origen", max_length=10, choices=_choices(ct.LeadSource), default=ct.LeadSource.PLACES.value
    )
    created_at = models.DateTimeField("creado", auto_now_add=True)
    updated_at = models.DateTimeField("actualizado", auto_now=True)
    refreshed_at = models.DateTimeField("refrescado de Places", null=True, blank=True)

    class Meta:
        ordering = [models.F("score").desc(nulls_last=True), "id"]
        indexes = [
            models.Index(fields=["status"], name="leads_lead_status_idx"),
            models.Index(fields=["score"], name="leads_lead_score_idx"),
            models.Index(fields=["telefono_normalizado"], name="leads_lead_tel_norm_idx"),
            models.Index(fields=["status", "next_action_at"], name="leads_lead_status_next_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(score__isnull=True) | models.Q(score__lte=100),
                name="leads_lead_score_0_100",
            ),
        ]

    def __str__(self) -> str:
        return self.nombre

    def save(self, *args, **kwargs):
        # El admin guarda "" en campos vacíos: "" chocaría con el unique de place_id.
        if not self.place_id:
            self.place_id = None
        self.telefono_normalizado = ct.normalize_phone(self.telefono)
        update_fields = kwargs.get("update_fields")
        if update_fields is not None and "telefono" in update_fields:
            kwargs["update_fields"] = {*update_fields, "telefono_normalizado"}
        super().save(*args, **kwargs)

    @property
    def maps_url(self) -> str:
        return ct.maps_url_for(self.place_id)

    def to_contract(self) -> ct.Lead:
        return ct.Lead(
            id=self.pk,
            nombre=self.nombre,
            status=ct.LeadStatus(self.status),
            place_id=self.place_id or None,
            rubro=self.rubro,
            localidad=self.localidad,
            direccion=self.direccion,
            telefono=self.telefono,
            web=self.web,
            rating=self.rating,
            user_rating_count=self.user_rating_count,
            types=list(self.types or []),
            web_check=dict(self.web_check or {}),
            instagram=self.instagram,
            brand_profile=dict(self.brand_profile or {}),
            score=self.score,
            motivo=self.motivo,
            servicio_sugerido=ct.ServiceKind(self.servicio_sugerido) if self.servicio_sugerido else None,
            next_action_at=self.next_action_at,
            source=ct.LeadSource(self.source),
            created_at=self.created_at,
            updated_at=self.updated_at,
            refreshed_at=self.refreshed_at,
        )

    @classmethod
    def from_contract(cls, lead: ct.Lead) -> "Lead":
        """Instancia (sin guardar) a partir de la dataclass. `id` falsy = nueva."""
        return cls(
            pk=lead.id or None,
            nombre=lead.nombre,
            status=ct.LeadStatus(lead.status).value,
            place_id=lead.place_id or None,
            rubro=lead.rubro,
            localidad=lead.localidad,
            direccion=lead.direccion,
            telefono=lead.telefono,
            web=lead.web,
            rating=lead.rating,
            user_rating_count=lead.user_rating_count,
            types=list(lead.types),
            web_check=dict(lead.web_check),
            score=lead.score,
            motivo=lead.motivo,
            servicio_sugerido=ct.ServiceKind(lead.servicio_sugerido).value if lead.servicio_sugerido else None,
            next_action_at=ct.ensure_aware(lead.next_action_at, "next_action_at"),
            source=ct.LeadSource(lead.source).value,
            refreshed_at=ct.ensure_aware(lead.refreshed_at, "refreshed_at"),
        )


class SearchTarget(models.Model):
    """Qué buscar en Google Places (1.D2): un rubro en una localidad.

    La búsqueda es `f"{rubro} en {localidad}"`; la localidad lleva provincia
    ("Marcos Juárez, Córdoba") para que Places no se confunda de pueblo. `rubro` y
    `localidad` se copian tal cual a los leads que salen de esta búsqueda.
    """

    rubro = models.CharField(max_length=120)
    localidad = models.CharField(max_length=120, help_text='Con provincia: "Leones, Córdoba".')
    activo = models.BooleanField(default=True)
    last_run_at = models.DateTimeField("última búsqueda", null=True, blank=True, editable=False)
    last_results = models.PositiveIntegerField("resultados última búsqueda", null=True, blank=True, editable=False)

    class Meta:
        ordering = ["localidad", "rubro"]
        verbose_name = "búsqueda (Places)"
        verbose_name_plural = "búsquedas (Places)"
        constraints = [
            models.UniqueConstraint(fields=["rubro", "localidad"], name="leads_searchtarget_rubro_localidad_uniq"),
        ]

    def __str__(self) -> str:
        return f"{self.rubro} en {self.localidad}"

    @property
    def text_query(self) -> str:
        return f"{self.rubro} en {self.localidad}"


class Interaction(models.Model):
    """Una entrada del historial de un lead."""

    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="interactions")
    kind = models.CharField("tipo", max_length=20, choices=_choices(ct.InteractionKind))
    text = models.TextField("texto", blank=True, default="")
    created_at = models.DateTimeField("fecha", auto_now_add=True)
    extra = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["created_at", "id"]
        verbose_name = "interacción"
        verbose_name_plural = "interacciones"

    def __str__(self) -> str:
        return f"{self.get_kind_display()}: {self.text[:60]}"

    def to_contract(self) -> ct.Interaction:
        return ct.Interaction(
            id=self.pk,
            lead_id=self.lead_id,
            kind=ct.InteractionKind(self.kind),
            text=self.text,
            created_at=self.created_at,
            extra=dict(self.extra or {}),
        )


class ReglaLead(models.Model):
    """Algo que Jarvis aprendió de los descartes de Ulises (apps/leads/aprender.py).

    Nace `propuesta` cuando un tipo de lead (rubro, localidad o tamaño) se descarta seguido y nunca
    funcionó. No cambia nada hasta que Ulises la confirma: `bajar` resta `ajuste` al puntaje,
    `bloquear` además deja de buscarlo y descarta solos los nuevos que aparezcan.
    """

    class Campo(models.TextChoices):
        RUBRO = "rubro", "Rubro"
        LOCALIDAD = "localidad", "Localidad"
        TAMANO = "tamano", "Tamaño"

    class Estado(models.TextChoices):
        PROPUESTA = "propuesta", "Para confirmar"
        BAJAR = "bajar", "Baja el puntaje"
        BLOQUEAR = "bloquear", "No buscar más"
        RECHAZADA = "rechazada", "Seguir igual"

    campo = models.CharField(max_length=10, choices=Campo.choices)
    valor = models.CharField(max_length=120)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PROPUESTA)
    ajuste = models.SmallIntegerField(default=-25)
    negativos = models.PositiveIntegerField(default=0)
    positivos = models.PositiveIntegerField(default=0)
    motivos = models.JSONField(default=list, blank=True)  # los motivos que más se repitieron
    extra = models.JSONField(default=dict, blank=True)  # búsquedas que se pausaron, para deshacer
    creada = models.DateTimeField(auto_now_add=True)
    decidida_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-creada"]
        verbose_name = "regla aprendida"
        verbose_name_plural = "reglas aprendidas"
        constraints = [models.UniqueConstraint(fields=["campo", "valor"], name="leads_regla_campo_valor_uniq")]

    def __str__(self) -> str:
        return f"{self.get_campo_display()} {self.valor}: {self.get_estado_display()}"

    @property
    def puntos(self) -> int:
        return abs(self.ajuste)

    @property
    def activa(self) -> bool:
        return self.estado in (self.Estado.BAJAR, self.Estado.BLOQUEAR)
