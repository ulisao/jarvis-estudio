from django.contrib import admin

from .models import RenderPieza


@admin.register(RenderPieza)
class RenderPiezaAdmin(admin.ModelAdmin):
    list_display = ("pieza", "version", "estado", "usd", "creado", "actualizado")
    list_filter = ("estado",)
    search_fields = ("pieza__idea", "error", "motivo_rechazo")
    readonly_fields = ("creado", "actualizado")
    raw_id_fields = ("pieza",)
