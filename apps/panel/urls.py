from django.urls import path

from . import (
    views,
    views_agenda,
    views_bandeja,
    views_aprobar,
    views_archivos,
    views_avisos,
    views_contactos,
    views_consultas,
    views_contenido,
    views_costos,
    views_finanzas,
    views_hoy,
    views_ideas,
    views_leads,
    views_marketing,
    views_marketing_hub,
    views_negocio,
    views_proyectos,
    views_sistema,
    views_tiktok,
)

app_name = "panel"

# Secciones que todavía no existen: página "Próximamente". Para construir una, sacarla de acá y
# agregar su `path(...)` con el mismo `name` (el sidebar ya apunta a `panel:<clave>`).
PROXIMAMENTE: dict[str, str] = {}

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("buscar/", views.buscar, name="buscar"),
    path("bandeja/accion/", views_bandeja.accion, name="bandeja_accion"),
    # Hoy y embudo (S4)
    path("hoy/", views_hoy.hoy, name="hoy"),
    path("embudo/", views_hoy.embudo, name="embudo"),
    # Agenda, tareas y compromisos (11.P3)
    path("agenda/", views_agenda.agenda, name="agenda"),
    path("agenda/tareas/nueva/", views_agenda.tarea_crear, name="tarea_crear"),
    path("agenda/tareas/<int:pk>/editar/", views_agenda.tarea_editar, name="tarea_editar"),
    path("agenda/tareas/<int:pk>/estado/", views_agenda.tarea_estado, name="tarea_estado"),
    path("agenda/tareas/<int:pk>/borrar/", views_agenda.tarea_borrar, name="tarea_borrar"),
    path("agenda/compromisos/nuevo/", views_agenda.compromiso_crear, name="compromiso_crear"),
    path("agenda/compromisos/<int:pk>/editar/", views_agenda.compromiso_editar, name="compromiso_editar"),
    path("agenda/compromisos/<int:pk>/borrar/", views_agenda.compromiso_borrar, name="compromiso_borrar"),
    # Ideas (11.P3)
    path("ideas/", views_ideas.ideas, name="ideas"),
    path("ideas/nueva/", views_ideas.idea_crear, name="idea_crear"),
    path("ideas/<int:pk>/editar/", views_ideas.idea_editar, name="idea_editar"),
    path("ideas/<int:pk>/borrar/", views_ideas.idea_borrar, name="idea_borrar"),
    # Proyectos (11.P3)
    path("proyectos/", views_proyectos.proyectos, name="proyectos"),
    path("proyectos/nuevo/", views_proyectos.proyecto_crear, name="proyecto_crear"),
    path("proyectos/<int:pk>/", views_proyectos.proyecto_detalle, name="proyecto_detalle"),
    path("proyectos/<int:pk>/estado/", views_proyectos.proyecto_estado, name="proyecto_estado"),
    path("proyectos/<int:pk>/borrar/", views_proyectos.proyecto_borrar, name="proyecto_borrar"),
    path("proyectos/<int:pk>/cobros/nuevo/", views_negocio.proyecto_cobro_nuevo, name="proyecto_cobro_nuevo"),
    path("proyectos/<int:pk>/horas/", views_negocio.proyecto_horas, name="proyecto_horas"),
    path("proyectos/<int:pk>/horas/<int:hpk>/borrar/", views_negocio.proyecto_horas_borrar, name="proyecto_horas_borrar"),
    # Presupuestos y cobros (S5)
    path("presupuestos/", views_negocio.presupuestos, name="presupuestos"),
    path("presupuestos/nuevo/", views_negocio.presupuesto_crear, name="presupuesto_crear"),
    path("presupuestos/<int:pk>/", views_negocio.presupuesto_detalle, name="presupuesto_detalle"),
    path("presupuestos/<int:pk>/recalcular/", views_negocio.presupuesto_recalcular, name="presupuesto_recalcular"),
    path("presupuestos/<int:pk>/estado/", views_negocio.presupuesto_estado, name="presupuesto_estado"),
    path("presupuestos/<int:pk>/pdf/", views_negocio.presupuesto_pdf, name="presupuesto_pdf"),
    path("presupuestos/<int:pk>/guardar-pdf/", views_negocio.presupuesto_guardar_pdf, name="presupuesto_guardar_pdf"),
    path("presupuestos/<int:pk>/aceptar/", views_negocio.presupuesto_aceptar, name="presupuesto_aceptar"),
    path("presupuestos/<int:pk>/items/nuevo/", views_negocio.presupuesto_item_nuevo, name="presupuesto_item_nuevo"),
    path("presupuestos/<int:pk>/items/<int:ipk>/borrar/", views_negocio.presupuesto_item_borrar, name="presupuesto_item_borrar"),
    path("presupuestos/<int:pk>/borrar/", views_negocio.presupuesto_borrar, name="presupuesto_borrar"),
    path("consultas/<int:pk>/presupuesto/", views_negocio.presupuesto_desde_consulta, name="presupuesto_desde_consulta"),
    path("cobros/", views_negocio.cobros, name="cobros"),
    path("cobros/<int:pk>/cobrado/", views_negocio.cobro_cobrado, name="cobro_cobrado"),
    path("cobros/<int:pk>/borrar/", views_negocio.cobro_borrar, name="cobro_borrar"),
    # Contactos (11.P3)
    path("contactos/", views_contactos.contactos, name="contactos"),
    path("contactos/nuevo/", views_contactos.contacto_crear, name="contacto_crear"),
    path("contactos/<int:pk>/", views_contactos.contacto_detalle, name="contacto_detalle"),
    path("contactos/<int:pk>/borrar/", views_contactos.contacto_borrar, name="contacto_borrar"),
    # Finanzas (11.P4)
    path("finanzas/", views_finanzas.finanzas, name="finanzas"),
    path("finanzas/movimientos/nuevo/", views_finanzas.movimiento_crear, name="movimiento_crear"),
    path("finanzas/movimientos/<int:pk>/editar/", views_finanzas.movimiento_editar, name="movimiento_editar"),
    path("finanzas/movimientos/<int:pk>/borrar/", views_finanzas.movimiento_borrar, name="movimiento_borrar"),
    # Contenido (11.P4)
    path("contenido/", views_contenido.contenido, name="contenido"),
    path("contenido/estrategia/", views_contenido.estrategia, name="estrategia"),
    path("contenido/nueva/", views_contenido.pieza_crear, name="pieza_crear"),
    path("contenido/<int:pk>/", views_contenido.pieza_detalle, name="pieza_detalle"),
    path("contenido/<int:pk>/estado/", views_contenido.pieza_estado, name="pieza_estado"),
    path("contenido/<int:pk>/publicada/", views_contenido.pieza_publicada, name="pieza_publicada"),
    path("contenido/<int:pk>/reenviar/", views_contenido.pieza_reenviar, name="pieza_reenviar"),
    path("contenido/<int:pk>/borrar/", views_contenido.pieza_borrar, name="pieza_borrar"),
    # Agente de marketing: render, descarga, métricas, grabación, ideas (12.P1, 12.M3)
    path("contenido/<int:pk>/generar/", views_marketing.pieza_generar, name="pieza_generar"),
    path("contenido/<int:pk>/render/", views_marketing.pieza_render, name="pieza_render"),
    path("contenido/<int:pk>/archivo/<int:version>/<str:nombre>", views_marketing.pieza_archivo, name="pieza_archivo"),
    path("contenido/<int:pk>/descargar/<int:version>/", views_marketing.pieza_descargar, name="pieza_descargar"),
    path("contenido/<int:pk>/metricas/", views_marketing.pieza_metricas, name="pieza_metricas"),
    path("contenido/<int:pk>/grabacion/", views_marketing.pieza_grabacion, name="pieza_grabacion"),
    path("contenido/render/<int:pk>/aprobar/", views_marketing.render_aprobar, name="render_aprobar"),
    path("contenido/render/<int:pk>/rechazar/", views_marketing.render_rechazar, name="render_rechazar"),
    path("contenido/estrategia/ideas/", views_marketing.estrategia_ideas, name="estrategia_ideas"),
    # Área de marketing (2026-12): semana, guiones y videos, radar y tendencias, métricas
    path("marketing/", views_marketing_hub.semana, name="marketing"),
    path("marketing/guiones-y-videos/", views_marketing_hub.produccion, name="marketing_produccion"),
    path("marketing/guiones/<int:pk>/grabado/", views_marketing_hub.guion_grabado, name="guion_grabado"),
    path("marketing/instagram/<int:pk>/", views_marketing_hub.ig_publicacion, name="ig_publicacion"),
    path("marketing/aprobar/", views_aprobar.aprobar_dia, name="marketing_aprobar"),
    path("marketing/aprobar/accion/", views_aprobar.aprobar_dia_accion, name="marketing_aprobar_accion"),
    path("marketing/tiktok/conectar/", views_tiktok.conectar, name="tiktok_conectar"),
    path("marketing/tiktok/volver/", views_tiktok.volver, name="tiktok_volver"),
    path("marketing/tiktok/desconectar/", views_tiktok.desconectar, name="tiktok_desconectar"),
    path("marketing/tiktok/<int:pk>/", views_tiktok.envio, name="tiktok_envio"),
    path("marketing/radar/", views_marketing_hub.radar, name="marketing_radar"),
    path("marketing/radar/aprender/", views_marketing_hub.radar_aprender, name="radar_aprender"),
    path("marketing/metricas/", views_marketing_hub.metricas, name="marketing_metricas"),
    # Archivos adjuntos y caption (S2)
    path("archivos/<str:modelo>/<int:pk>/subir/", views_archivos.archivos_subir, name="archivos_subir"),
    path("archivos/<str:modelo>/<int:pk>/zip/", views_archivos.archivos_zip, name="archivos_zip"),
    path("archivos/<int:pk>/ver/", views_archivos.archivo_ver, name="archivo_ver"),
    path("archivos/<int:pk>/descargar/", views_archivos.archivo_descargar, name="archivo_descargar"),
    path("archivos/<int:pk>/borrar/", views_archivos.archivo_borrar, name="archivo_borrar"),
    path("contenido/<int:pk>/caption/", views_archivos.pieza_caption, name="pieza_caption"),
    # Avisos: lo que antes llegaba por Telegram (2026-12)
    path("avisos/", views_avisos.avisos, name="avisos"),
    path("avisos/leidos/", views_avisos.avisos_leidos, name="avisos_leidos"),
    path("avisos/<int:pk>/boton/", views_avisos.aviso_boton, name="aviso_boton"),
    path("avisos/<int:pk>/archivo/<int:n>/", views_avisos.aviso_archivo, name="aviso_archivo"),
    # Sistema: estado de las tareas programadas (2026-12)
    path("sistema/", views_sistema.sistema, name="sistema"),
    # Costos (11.P4)
    path("costos/", views_costos.costos, name="costos"),
    # Leads (11.P2)
    path("leads/", views_leads.leads, name="leads"),
    path("leads/<int:pk>/", views_leads.lead_detalle, name="lead_detalle"),
    path("leads/<int:pk>/estado/", views_leads.lead_estado, name="lead_estado"),
    path("leads/<int:pk>/descartar/", views_leads.lead_descartar, name="lead_descartar"),
    path("leads/<int:pk>/nota/", views_leads.lead_nota, name="lead_nota"),
    path("leads/<int:pk>/resultado/", views_leads.lead_resultado, name="lead_resultado"),
    path("leads/<int:pk>/preparar/", views_leads.lead_preparar, name="lead_preparar"),
    path("leads/reglas/<int:pk>/", views_leads.regla_decidir, name="regla_decidir"),
    path("leads/<int:pk>/brief.md", views_leads.lead_brief, name="lead_brief"),
    path("leads/<int:pk>/brief-fotos.zip", views_leads.lead_brief_fotos, name="lead_brief_fotos"),
    path("leads/<int:pk>/instagram/<str:archivo>", views_leads.lead_instagram_foto, name="lead_instagram_foto"),
    # Consultas y planes (11.P2)
    path("consultas/", views_consultas.consultas, name="consultas"),
    path("consultas/planes/<int:pk>/", views_consultas.plan_detalle, name="plan_detalle"),
    path("consultas/planes/<int:pk>/editar/", views_consultas.plan_editar, name="plan_editar"),
    path("consultas/<int:pk>/", views_consultas.consulta_detalle, name="consulta_detalle"),
    path("consultas/<int:pk>/estado/", views_consultas.consulta_estado, name="consulta_estado"),
] + [
    path(f"{clave}/", views.proximamente, {"seccion": titulo, "clave": clave}, name=clave)
    for clave, titulo in PROXIMAMENTE.items()
]
