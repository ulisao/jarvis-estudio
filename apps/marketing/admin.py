from django.contrib import admin

from .models import (
    Ignorado,
    BriefSemanal,
    AnalisisPost,
    CuentaReferencia,
    EntregaSemanal,
    GuionReel,
    PostReferencia,
    PublicacionIG,
    RenderPieza,
    SlotPublicacion,
    Tendencia,
    VideoEditado,
)


@admin.register(RenderPieza)
class RenderPiezaAdmin(admin.ModelAdmin):
    list_display = ("pieza", "version", "estado", "usd", "creado", "actualizado")
    list_filter = ("estado",)
    search_fields = ("pieza__idea", "error", "motivo_rechazo")
    readonly_fields = ("creado", "actualizado")
    raw_id_fields = ("pieza",)


@admin.register(CuentaReferencia)
class CuentaReferenciaAdmin(admin.ModelAdmin):
    list_display = ("usuario", "nombre", "tipo", "activa", "seguidores", "ultima_lectura", "error")
    list_editable = ("activa", "tipo")
    list_filter = ("tipo", "activa")
    search_fields = ("usuario", "nombre", "notas")
    readonly_fields = ("seguidores", "ultima_lectura", "error")


@admin.register(PostReferencia)
class PostReferenciaAdmin(admin.ModelAdmin):
    list_display = ("cuenta", "fecha", "tipo", "es_reel", "likes", "comentarios", "vistas", "factor", "metrica",
                    "confianza", "es_outlier")
    list_filter = ("es_outlier", "confianza", "es_reel", "cuenta")
    search_fields = ("caption", "shortcode", "cuenta__usuario")
    readonly_fields = [f.name for f in PostReferencia._meta.fields]


@admin.register(AnalisisPost)
class AnalisisPostAdmin(admin.ModelAdmin):
    list_display = ("post", "tipo_gancho", "estructura", "formato_visual", "cta", "con_imagen", "usd", "error", "creado")
    list_filter = ("tipo_gancho", "estructura", "formato_visual", "con_imagen")
    search_fields = ("gancho", "por_que", "adaptacion", "post__cuenta__usuario")
    readonly_fields = [f.name for f in AnalisisPost._meta.fields]


@admin.register(BriefSemanal)
class BriefSemanalAdmin(admin.ModelAdmin):
    list_display = ("semana", "usd", "creado")
    readonly_fields = ("semana", "datos", "usd", "creado")


@admin.register(PublicacionIG)
class PublicacionIGAdmin(admin.ModelAdmin):
    list_display = ("fecha", "producto", "tipo", "alcance", "guardados", "compartidos", "likes", "vistas", "pieza")
    list_filter = ("producto", "tipo")
    search_fields = ("caption", "permalink")
    raw_id_fields = ("pieza",)
    readonly_fields = [f.name for f in PublicacionIG._meta.fields if f.name != "pieza"]


@admin.register(GuionReel)
class GuionReelAdmin(admin.ModelAdmin):
    list_display = ("semana", "numero", "titulo", "duracion_s", "grabado", "usd")
    list_editable = ("grabado",)
    list_filter = ("grabado", "semana")
    search_fields = ("titulo", "gancho", "guion", "caption")
    readonly_fields = ("usd", "creado")


@admin.register(VideoEditado)
class VideoEditadoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "estado", "semana", "duracion_original_s", "duracion_final_s", "actualizado")
    list_filter = ("estado",)
    search_fields = ("nombre", "transcripcion", "caption", "error")
    readonly_fields = ("origen_drive_id", "archivos", "drive_link", "error", "creado", "actualizado")


@admin.register(EntregaSemanal)
class EntregaSemanalAdmin(admin.ModelAdmin):
    list_display = ("semana", "link", "error", "actualizado")
    readonly_fields = ("carpeta_id", "link", "subidos", "error", "creado", "actualizado")


@admin.register(SlotPublicacion)
class SlotPublicacionAdmin(admin.ModelAdmin):
    list_display = ("fecha", "hora", "formato", "estado", "pieza", "guion", "motivo")
    list_editable = ("estado",)
    list_filter = ("semana", "formato", "estado")
    raw_id_fields = ("pieza", "guion")
    date_hierarchy = "fecha"


@admin.register(Tendencia)
class TendenciaAdmin(admin.ModelAdmin):
    list_display = ("semana", "tipo", "cuenta", "fuente", "puntaje", "likes", "vistas", "cancion", "usos")
    list_filter = ("semana", "tipo")
    search_fields = ("cuenta", "caption", "cancion", "artista")
    readonly_fields = [f.name for f in Tendencia._meta.fields if f.name != "idea"]


@admin.register(Ignorado)
class IgnoradoAdmin(admin.ModelAdmin):
    list_display = ("tipo", "valor", "motivo", "fuente", "creado")
    list_filter = ("tipo",)
