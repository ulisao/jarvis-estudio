# Guía de Jarvis del Estudio

> **Actualización 2026-11-08:** se eliminaron del proyecto la **voz** (Vapi, widget, `/voice/`, `/llamadas`, "Lo llamo después", voz local Whisper/Piper) y la **Fábrica** (`/armar`, `apps/factory`, `templates_repo/`, builder, Cloudflare Pages de previews). Las secciones marcadas *(eliminado)* quedan como nota histórica; las menciones sueltas a esas piezas en el resto de la guía están obsoletas. Ver `docs/CONTEXTO.md`.

Jarvis es tu herramienta interna (un solo usuario: vos). Prospecta comercios de la zona en
Google Places, los puntúa con Claude y te manda por Telegram un brief de lunes a viernes a
las 07:30 (hora de Córdoba) con tu agenda de Notion y Google Calendar y los mejores leads.
Además atiende las consultas de la web del estudio (Ulisao) y entiende mensajes de texto
libres ("recordame el jueves...") para anotarlos en Notion. El CRM es el Django Admin. Todo
gasto de API pasa por un guard de presupuesto (tope USD 10/mes) y **nunca se le manda nada
a un comercio ni a un cliente**: todo aviso llega solo a tu chat.

## Qué guía abrir

| Querés... | Abrí |
| --- | --- |
| Elegir servidor, instalar, cargar las claves una por una y hacer las primeras pruebas reales; backups y mudanza | [01 — Puesta en marcha](01-puesta-en-marcha.md) |
| Entender cómo está armado, qué hace cada contenedor y cada archivo, y por qué | [02 — Arquitectura](02-arquitectura.md) |
| Saber qué te llega solo y cuándo, qué comandos de Telegram hay, el admin y los costos | [03 — Uso diario](03-uso.md) |
| Instalar Jarvis gratis en Oracle Cloud (máquina ARM Always Free) y mudarlo desde la PC | [05 — Oracle Cloud](05-oracle-cloud.md) |
| Algo no anda: no llega el brief, el bot no contesta, error de Google... | [04 — Troubleshooting](04-troubleshooting.md) |

## Orden recomendado

1. Leé el resumen de la [sección 1 de 02](02-arquitectura.md#1-vista-general) (5 minutos).
2. Seguí [01](01-puesta-en-marcha.md) de arriba abajo. La Fase A anda sin ninguna clave.
3. Tené [03](03-uso.md) a mano para el día a día y [04](04-troubleshooting.md) para cuando algo falle.

## Otros documentos del repo

- `PENDIENTES_ULISES.md`: tu checklist original (pasos por clave); [01](01-puesta-en-marcha.md) lo reordena y lo verifica contra el código.
- `docs/decisiones.md`: decisiones que tomaron los agentes sin preguntarte (el porqué de cada cosa).
- `docs/CONTRATOS.md`: contrato de cada puerto, para cuando quieras cambiar algo del código.
- `docs/fases/`: la especificación original (solo lectura).
