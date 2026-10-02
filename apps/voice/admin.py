from django.contrib import admin

from apps.voice.models import Call, VapiAssistant
from apps.voice.services import resolve_callback


@admin.register(VapiAssistant)
class VapiAssistantAdmin(admin.ModelAdmin):
    list_display = ("name", "vapi_id", "synced_at")
    readonly_fields = ("name", "vapi_id", "config_hash", "synced_at")

    def has_add_permission(self, request):
        return False


@admin.register(Call)
class CallAdmin(admin.ModelAdmin):
    """Solo lectura: lo escribe el webhook de Vapi."""

    list_display = (
        "created_at", "nombre", "negocio", "telefono", "resultado",
        "duracion_seg", "costo_usd", "callback_pendiente", "lead_id",
    )
    list_filter = ("resultado", "callback_pendiente", "reportado", ("created_at", admin.DateFieldListFilter))
    search_fields = ("vapi_call_id", "nombre", "negocio", "telefono", "resumen")
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    actions = ["marcar_devuelto"]

    @admin.action(description="Marcar como devuelto")
    def marcar_devuelto(self, request, queryset):
        n = sum(resolve_callback(pk) for pk in queryset.values_list("pk", flat=True))
        self.message_user(request, f"{n} callback(s) marcados como devueltos.")

    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in self.model._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
