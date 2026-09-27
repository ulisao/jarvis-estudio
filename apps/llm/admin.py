from django.contrib import admin

from .models import ScoreBatch


@admin.register(ScoreBatch)
class ScoreBatchAdmin(admin.ModelAdmin):
    """Solo lectura: los batches los maneja `apps.llm.tasks`."""

    list_display = (
        "batch_id", "status", "created_at", "closed_at", "n_leads", "results_count", "discarded_count",
    )
    list_filter = ("status",)
    search_fields = ("batch_id",)
    date_hierarchy = "created_at"

    @admin.display(description="leads")
    def n_leads(self, obj: ScoreBatch) -> int:
        return len(obj.lead_ids or [])

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
