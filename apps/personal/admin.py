from django.contrib import admin, messages

from .models import GoogleCredential, NotionSource


@admin.register(NotionSource)
class NotionSourceAdmin(admin.ModelAdmin):
    list_display = ("nombre", "activo", "escribible", "database_id", "prop_titulo", "prop_fecha", "prop_estado", "orden")
    list_editable = ("activo", "orden")
    list_filter = ("activo",)
    actions = ["limpiar_cache"]

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        from .notion import clear_cache

        clear_cache()

    @admin.action(description="Vaciar la caché de Notion (releer en el próximo mensaje)")
    def limpiar_cache(self, request, queryset):
        from .notion import clear_cache

        clear_cache()
        self.message_user(request, "Caché de Notion vaciada.", messages.SUCCESS)


@admin.register(GoogleCredential)
class GoogleCredentialAdmin(admin.ModelAdmin):
    """Solo para ver si hay credencial y borrarla; la alta es `manage.py google_calendar_auth`."""

    list_display = ("__str__", "scopes", "expires_at", "updated_at")
    fields = ("scopes", "expires_at", "created_at", "updated_at")
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
