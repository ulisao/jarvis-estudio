# Plantillas de la Fábrica

| Carpeta | Tarea | Qué es |
| --- | --- | --- |
| `landing/` | 3.F1 | Landing de una página, Next.js export estático |
| `bot_whatsapp/` | 3.F2 | Flujo n8n de preguntas frecuentes (pendiente) |
| `recepcionista/` | 3.F3 | Asistente de voz parametrizado (pendiente) |

Cada plantilla se parametriza con un `content.json` que genera la IA (3.I1) y revisa Ulises.

## Formato base de `content.json` (común a todas las plantillas)

Estos campos significan lo mismo en todas las plantillas. Cada plantilla agrega los suyos
y tiene su propio `schema.json` (JSON Schema draft-07).

| Campo | Tipo | Notas |
| --- | --- | --- |
| `version` | `1` | Versión del formato. |
| `nombre` | texto | Nombre comercial. |
| `rubro` | texto | Ej. "Panadería". |
| `eslogan` | texto | Una línea. |
| `direccion` | texto | Calle y número. |
| `localidad` | texto | Ej. "Marcos Juárez, Córdoba". |
| `whatsapp` | texto | Solo dígitos, internacional sin `+` (`5493472123456`), 10–15 dígitos. |
| `horarios` | lista de `{dias, horas}` | 1–7 filas. Ej. `{"dias": "Lunes a viernes", "horas": "8 a 12:30"}`. |
| `servicios` | lista de `{titulo, descripcion, precio?}` | La landing pide 3–6. `precio` solo si es real. |

Reglas comunes:

- **`"[COMPLETAR]"`**: cualquier campo de texto (también `whatsapp` y los colores) admite
  este valor cuando la IA no lo puede inferir. El build no falla: lo marca en amarillo en
  el preview y `npm run validate` lista esos campos.
- **Nada inventado**: reseñas, precios y premios salen solo de lo que carga Ulises.
- Textos: 1–2000 caracteres, no vacíos ni solo espacios.
- Campos desconocidos hacen fallar la validación (atrapa errores de tipeo de la IA).

### Agregados de la landing (3.F1)

| Campo | Tipo | Notas |
| --- | --- | --- |
| `colores` | `{primario, secundario}` | `#RRGGBB` o `[COMPLETAR]` (usa un color por defecto). |
| `textos` | objeto | Obligatorios: `hero_subtitulo`, `cta`, `sobre_nosotros`. Opcionales: `servicios_titulo`, `sobre_nosotros_titulo`, `resenas_titulo`, `ubicacion_titulo`, `whatsapp_mensaje`. |
| `resenas` | lista de `{texto, autor}` | Opcional, máx. 12. Las carga Ulises; no admite `[COMPLETAR]`. Vacía u omitida: la sección no aparece. |

El bot de WhatsApp (3.F2) reusa la base y agrega sus preguntas frecuentes.
