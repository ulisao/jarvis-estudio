from django.contrib import admin

from .models import ApiCost


@admin.register(ApiCost)
class ApiCostAdmin(admin.ModelAdmin):
    """Solo lectura: los gastos se registran únicamente con `core.costs.track()`."""

    list_display = ("fecha", "proveedor", "concepto", "usd")
    list_filter = ("proveedor", "fecha")
    search_fields = ("concepto",)
    date_hierarchy = "fecha"
    readonly_fields = ("fecha", "proveedor", "concepto", "usd", "metadata")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
