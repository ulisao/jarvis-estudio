"""Django Admin = el CRM de Ulises (1.D1)."""

from __future__ import annotations

from django.contrib import admin, messages
from django.db.models import F
from django.utils import timezone
from django.utils.html import format_html

from core.contracts import types as ct

from .models import Interaction, Lead, ReglaLead, SearchTarget


class ScoreRangeFilter(admin.SimpleListFilter):
    title = "score"
    parameter_name = "score_rango"

    RANGES = {
        "alto": ("Alto (70–100)", 70, 100),
        "medio": ("Medio (40–69)", 40, 69),
        "bajo": ("Bajo (0–39)", 0, 39),
    }

    def lookups(self, request, model_admin):
        return [(key, label) for key, (label, _, _) in self.RANGES.items()] + [
            ("sin", "Sin puntuar")
        ]

    def queryset(self, request, queryset):
        value = self.value()
        if value == "sin":
            return queryset.filter(score__isnull=True)
        if value in self.RANGES:
            _, low, high = self.RANGES[value]
            return queryset.filter(score__gte=low, score__lte=high)
        return queryset


class InteractionInline(admin.TabularInline):
    model = Interaction
    extra = 1
    fields = ("created_at", "kind", "text", "extra")
    readonly_fields = ("created_at",)
    ordering = ("created_at", "id")


@admin.register(Lead)
class LeadAdmin(admin.ModelAdmin):
    list_display = (
        "nombre",
        "rubro",
        "localidad",
        "score",
        "status",
        "next_action_at",
        "telefono",
        "instagram",
        "instagram_estado",
        "maps_link",
    )
    list_filter = (
        "status", "rubro", "localidad", ScoreRangeFilter, "source", "servicio_sugerido", "instagram_estado"
    )
    search_fields = ("nombre", "telefono", "telefono_normalizado", "direccion", "web", "place_id", "instagram")
    ordering = (F("score").desc(nulls_last=True), "id")
    list_per_page = 50
    date_hierarchy = "created_at"
    actions = ["marcar_descartado"]
    inlines = [InteractionInline]
    readonly_fields = (
        "maps_link", "telefono_normalizado", "brand_profile", "instagram_perfil", "created_at", "updated_at",
        "refreshed_at",
    )
    fieldsets = (
        (None, {"fields": ("nombre", "status", "next_action_at", "rubro", "localidad", "source")}),
        (
            "Contacto",
            {"fields": ("telefono", "telefono_normalizado", "direccion", "web", "maps_link")},
        ),
        ("Instagram y marca", {"fields": ("instagram", "instagram_estado", "instagram_perfil", "brand_profile")}),
        ("Puntuación (IA)", {"fields": ("score", "motivo", "servicio_sugerido")}),
        (
            "Datos de Places",
            {
                "classes": ("collapse",),
                "fields": ("place_id", "rating", "user_rating_count", "types", "web_check"),
            },
        ),
        ("Fechas", {"fields": ("created_at", "updated_at", "refreshed_at")}),
    )

    @admin.display(description="Maps")
    def maps_link(self, obj: Lead) -> str:
        if not obj.maps_url:
            return "—"
        return format_html('<a href="{}" target="_blank" rel="noopener">Ver en Maps</a>', obj.maps_url)

    @admin.action(description="Marcar descartado")
    def marcar_descartado(self, request, queryset):
        leads = list(queryset.exclude(status=ct.LeadStatus.DESCARTADO.value))
        ids = [lead.pk for lead in leads]
        Lead.objects.filter(pk__in=ids).update(
            status=ct.LeadStatus.DESCARTADO.value, next_action_at=None, updated_at=timezone.now(),
            descartado_en=timezone.now(),  # cuenta para lo que aprende Jarvis (apps/leads/aprender.py)
        )
        Interaction.objects.bulk_create(
            Interaction(
                lead=lead,
                kind=ct.InteractionKind.ESTADO.value,
                text=f"{lead.status} → {ct.LeadStatus.DESCARTADO.value} (admin)",
                extra={"from": lead.status, "to": ct.LeadStatus.DESCARTADO.value},
            )
            for lead in leads
        )
        self.message_user(request, f"{len(ids)} lead(s) marcados como descartados.", messages.SUCCESS)


@admin.register(SearchTarget)
class SearchTargetAdmin(admin.ModelAdmin):
    list_display = ("rubro", "localidad", "activo", "last_run_at", "last_results")
    list_editable = ("activo",)
    list_filter = ("activo", "localidad", "rubro")
    search_fields = ("rubro", "localidad")
    readonly_fields = ("last_run_at", "last_results")
    actions = ["activar", "desactivar"]

    @admin.action(description="Activar")
    def activar(self, request, queryset):
        n = queryset.update(activo=True)
        self.message_user(request, f"{n} búsqueda(s) activadas.", messages.SUCCESS)

    @admin.action(description="Desactivar")
    def desactivar(self, request, queryset):
        n = queryset.update(activo=False)
        self.message_user(request, f"{n} búsqueda(s) desactivadas.", messages.SUCCESS)


@admin.register(Interaction)
class InteractionAdmin(admin.ModelAdmin):
    list_display = ("created_at", "lead", "kind", "text")
    list_filter = ("kind",)
    search_fields = ("text", "lead__nombre")
    list_select_related = ("lead",)
    raw_id_fields = ("lead",)
    ordering = ("-created_at", "-id")


@admin.register(ReglaLead)
class ReglaLeadAdmin(admin.ModelAdmin):
    """Lo que Jarvis aprendió de los descartes (apps/leads/aprender.py). Se decide desde el panel."""

    list_display = ("campo", "valor", "estado", "ajuste", "negativos", "positivos", "creada", "decidida_en")
    list_filter = ("estado", "campo")
