from django.contrib import admin, messages

from .models import NotionSource


@admin.register(NotionSource)
class NotionSourceAdmin(admin.ModelAdmin):
    list_display = ("nombre", "activo", "database_id", "prop_titulo", "prop_fecha", "prop_estado", "orden")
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
