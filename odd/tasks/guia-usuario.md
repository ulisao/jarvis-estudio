# Guía de usuario de Jarvis

## Objetivo
Cuatro documentos en `docs/guia/` para que Ulises pueda poner en marcha, entender, usar y arreglar Jarvis sin depender de los agentes.

## Problema / por qué
Todo el código lo escribieron agentes; Ulises no conoce los archivos ni el flujo. Si algo se rompe en producción necesita una referencia local y versionada.

## Alcance
- `docs/guia/01-puesta-en-marcha.md`: paso a paso desde cero (servidor: VPS pago, decidido el 2026-10-14) hasta la primera prueba real, claves ordenadas de lo más barato/simple a lo más complejo.
- `docs/guia/02-arquitectura.md`: cómo funciona y qué hace cada archivo del repo (excepto `docs/fases/` y el detalle de cada test).
- `docs/guia/03-uso.md`: cómo usarlo día a día (Telegram, admin, widget, Fábrica).
- `docs/guia/04-troubleshooting.md`: síntomas → causa → cómo verificar → cómo arreglar.
- `docs/guia/README.md`: índice.

## Restricciones
- Solo documentación; no se toca código.
- Español, mismo registro que los docs existentes del repo.
- Todo comando, ruta, variable y nombre de comando debe existir en el código (verificado, no inventado).
- Reflejar decisiones vigentes: voz local apagada (profile `voice`), 4.T2 solo texto, brief 07:30 lun–vie, sin servidor todavía (VPS decidido, sin contratar).

## Tareas
- [x] T1 — `02-arquitectura.md` (mapa completo de archivos y flujos). Ruta: delegado (writer; requiere leer ~200 archivos → gatillo de mapeo/escritura).
- [x] T2 — `01-puesta-en-marcha.md`, `03-uso.md`, `04-troubleshooting.md`, `README.md`. Ruta: delegado (writer; 4 archivos no triviales).

## Criterios de aceptación
- Cada archivo de código de primer nivel aparece explicado en 02.
- Los comandos de 01/03/04 corren tal cual (los de solo lectura se verifican con `docker compose` o `manage.py help`).
- Links internos entre guías funcionan.

## Checks
- TDD: no aplica (solo docs). Checks: lectura estructural, verificación de comandos/rutas citados con `rg`, `docker compose config`, `manage.py help`.

## Entrega
- Estrategia: `single-pr` (solo docs). Commits por tarea en `docs/guia-usuario`; merge a `integracion` lo decide Ulises.

## Progreso
- Rama creada desde `integracion` (035032f).
- T1 hecha: `f22c319`, 823 líneas; readback de secciones 1–6 y spot check de compose/beat contra el código.

- T2 hecha: `545cf8a` (01: 763, 03: 361, 04: 666, README: 32 líneas). Checks del writer: `docker compose config --services` (y profiles), `manage.py help`, links relativos sin rotos, variables UPPER_SNAKE contra el repo. Readback del Despachante: commit y secciones; gap de `callback_pendiente` verificado con `rg`. Pytest no corrido (solo docs).
- Extra: `docs/IDEAS.md` (`0cac2f7`), pedido por Ulises.

## Gaps de código encontrados (no corregidos, fuera de alcance)
- `Call.callback_pendiente` nunca vuelve a `False` → "Para devolver" crece sin fin (verificado).
- `builds/` nunca se limpia localmente (cada build con su `node_modules`).
- Fallas de lectura de Notion/Calendar devuelven vacío → el brief dice "Nada agendado" en vez de "No pude leer…".
- gunicorn sin `--timeout` (30 s) con lenguaje natural dentro del request del webhook.
- `[4.T1]` en `docs/decisiones.md` quedó desactualizada (dice 08:00).
- `main` solo tiene el commit inicial; el código está en `integracion`.

## Próximo paso
Ulises decide el merge de `docs/guia-usuario` y si los gaps pasan a la cola.
