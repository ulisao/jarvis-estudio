"""Navegación del sidebar. `clave` = nombre de URL en el namespace `panel` y valor de `seccion`."""

from __future__ import annotations

# (clave, etiqueta, icono SVG de `templatetags/panel_tags.ICONS`, grupo)
NAV = [
    ("inicio", "Inicio", "home", "principal"),
    ("hoy", "Hoy", "bolt", "principal"),
    ("leads", "Leads", "target", "principal"),
    ("consultas", "Consultas", "inbox", "principal"),
    ("agenda", "Agenda", "calendar", "trabajo"),
    ("proyectos", "Proyectos", "layers", "trabajo"),
    ("ideas", "Ideas", "bulb", "trabajo"),
    ("contactos", "Contactos", "users", "trabajo"),
    ("presupuestos", "Presupuestos", "inbox", "estudio"),
    ("cobros", "Cobros", "coins", "estudio"),
    ("finanzas", "Finanzas", "coins", "estudio"),
    ("contenido", "Contenido", "film", "estudio"),
    ("embudo", "Embudo", "target", "estudio"),
    ("costos", "Costos", "gauge", "estudio"),
]
GRUPOS = [("principal", None), ("trabajo", "Trabajo"), ("estudio", "Estudio")]
