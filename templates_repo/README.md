# Plantillas de la Fábrica

| Carpeta | Tarea | Qué es |
| --- | --- | --- |
| `landing/` | 3.F1 | Landing de una página, Next.js export estático |
| `bot_whatsapp/` | 3.F2 | Flujo n8n de preguntas frecuentes para la WhatsApp Cloud API del cliente |
| `recepcionista/` | 3.F3 | Asistente de voz de Vapi para la cuenta del cliente (derivado de 2.V1) |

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
| `textos` | objeto | Obligatorios: `hero_subtitulo`, `cta`, `sobre_nosotros`. Opcionales: `servicios_titulo`, `sobre_nosotros_titulo`, `resenas_titulo`, `ubicacion_titulo`, `galeria_titulo`, `whatsapp_mensaje`. |
| `resenas` | lista de `{texto, autor, estrellas?}` | Opcional, máx. 12. Las carga Ulises; no admite `[COMPLETAR]`. `estrellas` 1–5 (default 5). Vacía u omitida: la sección no aparece. |
| `diseno` | `{hero?, servicios?, tipografia?, estilo?}` | Opcional (5.F1). `hero`: `foto` \| `dividido` \| `tipografico`; `servicios`: `tarjetas` \| `lista` \| `grilla_iconos`; `tipografia`: `moderna` \| `clasica` \| `calida` \| `industrial`; `estilo`: `claro` \| `oscuro` \| `calido`. Lo que falta toma el default del rubro. |
| `galeria` | lista de `{src, alt}` | Opcional (5.F1), máx. 8. `src`: `/fotos/...` o `https://...`. Omitida: fotos de stock del rubro; `[]`: sin galería; si hay, la primera también es el hero. |

### Agregados del bot de WhatsApp (3.F2)

Reusa la base tal cual (salvo `servicios`: 1–20 en vez de 3–6) y agrega:

| Campo | Tipo | Notas |
| --- | --- | --- |
| `faqs` | lista de `{pregunta, respuesta, palabras_clave?}` | Obligatorio (puede ser `[]`), máx. 30. Respuestas reales o `[COMPLETAR]` (el bot deriva a una persona en vez de mandarlo). |
| `derivar_a` | `{email, pausa_horas?}` | A quién avisar cuando piden una persona. `email` admite `[COMPLETAR]`; `pausa_horas` 0–168 (12). |
| `mensajes` | `{bienvenida?, no_entendi?, derivacion?}` | Opcional; si falta, textos por defecto. |

Detalle en `bot_whatsapp/README.md`.

### Agregados del recepcionista IA (3.F3)

Reusa la base (`servicios` 1–20; `precio` **no** admite `[COMPLETAR]`) y las `faqs` del bot, y agrega:

| Campo | Tipo | Notas |
| --- | --- | --- |
| `derivar_a` | `{nombre?, whatsapp?, telefono?, email?}` | Contacto del dueño que el asistente le pasa a quien llama. Al menos uno; admiten `[COMPLETAR]`. |
| `agenda` | `{toma_turnos: false}` o `{toma_turnos: true, franjas: [{dias, horas}], duracion_minutos?, indicaciones?}` | Obligatorio. El asistente informa franjas; no reserva. |
| `saludo` | texto, opcional | Reemplaza el cierre de la primera frase (la presentación y el aviso de grabación son fijos). Sin `[COMPLETAR]`. |
| `voz` | `{proveedor, id}`, opcional | Voz de Vapi; por defecto azure `es-AR-ElenaNeural`. Sin `[COMPLETAR]`. |

Detalle en `recepcionista/README.md`.
