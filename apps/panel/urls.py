from django.urls import path

from . import (
    views,
    views_agenda,
    views_archivos,
    views_contactos,
    views_consultas,
    views_contenido,
    views_costos,
    views_finanzas,
    views_hoy,
    views_ideas,
    views_leads,
    views_marketing,
    views_proyectos,
)

app_name = "panel"

# Secciones que todavía no existen: página "Próximamente". Para construir una, sacarla de acá y
# agregar su `path(...)` con el mismo `name` (el sidebar ya apunta a `panel:<clave>`).
PROXIMAMENTE: dict[str, str] = {}

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("buscar/", views.buscar, name="buscar"),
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
    # Archivos adjuntos y caption (S2)
    path("archivos/<str:modelo>/<int:pk>/subir/", views_archivos.archivos_subir, name="archivos_subir"),
    path("archivos/<str:modelo>/<int:pk>/zip/", views_archivos.archivos_zip, name="archivos_zip"),
    path("archivos/<int:pk>/ver/", views_archivos.archivo_ver, name="archivo_ver"),
    path("archivos/<int:pk>/descargar/", views_archivos.archivo_descargar, name="archivo_descargar"),
    path("archivos/<int:pk>/borrar/", views_archivos.archivo_borrar, name="archivo_borrar"),
    path("contenido/<int:pk>/caption/", views_archivos.pieza_caption, name="pieza_caption"),
    # Costos (11.P4)
    path("costos/", views_costos.costos, name="costos"),
    # Leads (11.P2)
    path("leads/", views_leads.leads, name="leads"),
    path("leads/<int:pk>/", views_leads.lead_detalle, name="lead_detalle"),
    path("leads/<int:pk>/estado/", views_leads.lead_estado, name="lead_estado"),
    path("leads/<int:pk>/descartar/", views_leads.lead_descartar, name="lead_descartar"),
    path("leads/<int:pk>/nota/", views_leads.lead_nota, name="lead_nota"),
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
