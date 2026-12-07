from django.contrib import admin

from .models import EstadoTarea


@admin.register(EstadoTarea)
class EstadoTareaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "ultimo_ok", "ultimo_error_en", "corridas", "fallas")
    readonly_fields = [f.name for f in EstadoTarea._meta.fields]
