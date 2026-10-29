from django.contrib import admin, messages
from django.db import transaction

from .models import Consulta
from .tasks import procesar_consulta


@admin.register(Consulta)
class ConsultaAdmin(admin.ModelAdmin):
    list_display = ("recibida", "nombre", "negocio", "necesidad", "contacto", "instagram", "estado", "plan_url")
    list_filter = ("estado", "necesidad")
    search_fields = ("nombre", "negocio", "contacto", "instagram", "detalle")
    readonly_fields = ("ip_hash", "recibida", "creado_cliente", "plan_generado", "procesando_desde", "intentos")
    actions = ["regenerar_plan", "publicar_plan_guardado"]

    @admin.action(description="Regenerar plan")
    def regenerar_plan(self, request, queryset):
        ids = list(queryset.values_list("id", flat=True))
        for consulta_id in ids:
            transaction.on_commit(lambda i=consulta_id: procesar_consulta.delay(i, regenerar=True))
        self.message_user(request, f"Regenerando {len(ids)} plan(es).", messages.INFO)

    @admin.action(description="Publicar el plan guardado (sin volver a pagar)")
    def publicar_plan_guardado(self, request, queryset):
        ids = list(queryset.exclude(plan_markdown="").values_list("id", flat=True))
        for consulta_id in ids:
            transaction.on_commit(
                lambda i=consulta_id: procesar_consulta.delay(i, regenerar=True, publicar_guardado=True)
            )
        self.message_user(request, f"Publicando {len(ids)} plan(es) guardado(s).", messages.INFO)
