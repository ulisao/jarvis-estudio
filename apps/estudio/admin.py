from django.contrib import admin

from . import models as m


@admin.register(m.Tarea)
class TareaAdmin(admin.ModelAdmin):
    list_display = ("titulo", "fecha", "hora", "estado", "lugar")
    list_filter = ("estado",)
    search_fields = ("titulo", "notas")
    readonly_fields = ("creada", "actualizada")


@admin.register(m.Compromiso)
class CompromisoAdmin(admin.ModelAdmin):
    list_display = ("titulo", "inicio", "todo_el_dia", "lugar")
    list_filter = ("todo_el_dia",)
    search_fields = ("titulo", "notas")


@admin.register(m.Idea)
class IdeaAdmin(admin.ModelAdmin):
    list_display = ("titulo", "etiqueta", "creada")
    search_fields = ("titulo", "notas", "etiqueta")
    readonly_fields = ("creada",)


@admin.register(m.Proyecto)
class ProyectoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "area", "estado", "proximo_paso", "actualizado")
    list_filter = ("estado", "area")
    search_fields = ("nombre", "notas", "proximo_paso")
    readonly_fields = ("actualizado",)


@admin.register(m.Contacto)
class ContactoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "relacion", "telefono", "instagram", "cumpleanos")
    search_fields = ("nombre", "relacion", "telefono", "email", "instagram")
    raw_id_fields = ("lead", "consulta")


@admin.register(m.Movimiento)
class MovimientoAdmin(admin.ModelAdmin):
    list_display = ("fecha", "concepto", "tipo", "monto", "moneda", "categoria")
    list_filter = ("tipo", "moneda", "categoria")
    search_fields = ("concepto", "categoria", "notas")
    date_hierarchy = "fecha"


@admin.register(m.PiezaContenido)
class PiezaContenidoAdmin(admin.ModelAdmin):
    list_display = ("idea", "estado", "pilar", "formato", "semana", "fecha", "es_demo", "tema")
    list_filter = ("estado", "pilar", "formato", "semana", "es_demo")
    search_fields = ("idea", "texto", "rubro", "tema", "clave_catalogo")


@admin.register(m.PlanTrabajo)
class PlanTrabajoAdmin(admin.ModelAdmin):
    list_display = ("titulo", "estado", "consulta", "creado")
    list_filter = ("estado",)
    search_fields = ("titulo", "markdown")
    raw_id_fields = ("consulta",)
    readonly_fields = ("creado", "actualizado")
