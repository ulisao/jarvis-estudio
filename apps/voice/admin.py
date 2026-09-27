from django.contrib import admin

from apps.voice.models import VapiAssistant


@admin.register(VapiAssistant)
class VapiAssistantAdmin(admin.ModelAdmin):
    list_display = ("name", "vapi_id", "synced_at")
    readonly_fields = ("name", "vapi_id", "config_hash", "synced_at")

    def has_add_permission(self, request):
        return False
