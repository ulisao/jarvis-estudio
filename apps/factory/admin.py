from django.contrib import admin, messages
from django.utils.html import format_html

from .models import Deliverable


def _set_estado(estado: str, label: str):
    @admin.action(description=f"Marcar como {label}")
    def action(modeladmin, request, queryset):
        n = queryset.update(estado=estado)
        modeladmin.message_user(request, f"{n} borrador(es) marcados como {label}.", messages.SUCCESS)

    action.__name__ = f"marcar_{estado}"
    return action


@admin.register(Deliverable)
class DeliverableAdmin(admin.ModelAdmin):
    list_display = ("id", "lead_id", "kind", "estado", "preview", "n_pendientes", "modelo_economico", "created_at")
    list_filter = ("kind", "estado", "modelo_economico", "created_at")
    search_fields = ("lead_id", "pages_project", "preview_url")
    readonly_fields = (
        "lead_id", "kind", "preview", "preview_url", "build_path", "pages_project", "content", "pendientes",
        "modelo", "modelo_economico", "error", "nota", "preview_borrado_at", "created_at", "updated_at",
    )
    fields = ("estado", *readonly_fields)
    actions = [
        _set_estado(Deliverable.Estado.BORRADOR, "borrador"),
        _set_estado(Deliverable.Estado.ENVIADO, "enviado"),
        _set_estado(Deliverable.Estado.APROBADO, "aprobado"),
        _set_estado(Deliverable.Estado.DESCARTADO, "descartado"),
    ]

    @admin.display(description="Preview")
    def preview(self, obj):
        if obj.preview_url:
            return format_html('<a href="{}" target="_blank" rel="noopener noreferrer">abrir</a>', obj.preview_url)
        return obj.build_path or "-"

    @admin.display(description="[COMPLETAR]")
    def n_pendientes(self, obj):
        return len(obj.pendientes or [])

    def has_add_permission(self, request):
        return False  # los arma la Fábrica (/armar o la tarea build_deliverable)
