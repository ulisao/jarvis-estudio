"""Navegación del sidebar, ordenada por área. `clave` = nombre de URL en el namespace `panel` y
valor de `seccion` (el ítem que se resalta)."""

from __future__ import annotations

# (clave, etiqueta, icono SVG de `templatetags/panel_tags.ICONS`, grupo)
NAV = [
    ("inicio", "Inicio", "home", "principal"),
    ("hoy", "Hoy", "bolt", "principal"),
    ("avisos", "Avisos", "bell", "principal"),
    # Ventas: de dónde sale la plata nueva
    ("leads", "Leads", "target", "ventas"),
    ("consultas", "Consultas", "inbox", "ventas"),
    ("presupuestos", "Presupuestos", "file", "ventas"),
    ("embudo", "Embudo", "funnel", "ventas"),
    # Marketing: el equipo de Instagram
    ("marketing", "Esta semana", "spark", "marketing"),
    ("contenido", "Contenido", "film", "marketing"),
    ("marketing_produccion", "Guiones y videos", "mic", "marketing"),
    ("marketing_radar", "Radar y tendencias", "radar", "marketing"),
    ("marketing_metricas", "Métricas", "chart", "marketing"),
    # Día a día
    ("agenda", "Agenda", "calendar", "trabajo"),
    ("proyectos", "Proyectos", "layers", "trabajo"),
    ("ideas", "Ideas", "bulb", "trabajo"),
    ("contactos", "Contactos", "users", "trabajo"),
    # Plata
    ("cobros", "Cobros", "coins", "plata"),
    ("finanzas", "Finanzas", "wallet", "plata"),
    ("costos", "Costos de IA", "gauge", "plata"),
    # Sistema
    ("sistema", "Sistema", "pulse", "sistema"),
]
GRUPOS = [
    ("principal", None),
    ("ventas", "Ventas"),
    ("marketing", "Marketing"),
    ("trabajo", "Día a día"),
    ("plata", "Plata"),
    ("sistema", None),
]

# Pestañas del área de marketing (clave de URL, etiqueta). Todas comparten la barra de pestañas.
MARKETING_TABS = [
    ("marketing", "Semana"),
    ("contenido", "Calendario"),
    ("marketing_produccion", "Guiones y videos"),
    ("marketing_radar", "Radar y tendencias"),
    ("marketing_metricas", "Métricas"),
    ("estrategia", "Estrategia"),
]
