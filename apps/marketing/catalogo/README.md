# Catálogo de piezas ya producidas

Fuente (local, git-excluida): `.tmp-mkt/plan/` (zip `baretta_plan_instagram_nov_dic_2026`) y
`.tmp-mkt/redes/` (zip `baretta_redes_30_dias`). Se carga con
`python manage.py cargar_catalogo [--archivo ruta.json ...]` (idempotente por `clave`;
guarda `PiezaContenido.clave_catalogo`, estado `programado`).

- `plan_nov_dic_2026.json` — 17 piezas (una por carpeta fechada), `fecha` = fecha de la carpeta,
  `semana` = `lanzamiento` (9–15/11) y `s1`..`s3` por semana. Carruseles y posts traen solo el
  caption (el texto de los slides vive en los PNG); las historias, la descripción de stickers
  de `LEEME_stickers.md`.
- `redes_30_dias.json` — 19 piezas (C1–C8, H1–H6, S1–S5), `fecha` null, `dia` = día
  del calendario, `semana` por día (1–7 s1, 8–14 s2, 15–21 s3, 22–30 s4). `texto` = slides /
  locución / texto de historia, `---` y el caption.

`pilar` y `objetivo` están inferidos (redes: Educativo→educacion, Antes y después→demostracion,
Detrás de escena→persona, Autoridad local y Venta suave→confianza). No son piezas y se omiten:
las 10 destacadas, la bio del perfil, el primer post fijado, las plantillas de DM
(`00_Perfil_y_destacadas/`, y las secciones finales de `calendario.md`).

**Sin reels (2026-11-07):** se quitaron los 4 reels del plan (RS1–RS4: `plan-2026-11-12-reel-demo-breve`,
`plan-2026-11-19-reel-whatsapp`, `plan-2026-11-26-reel-antes-del-codigo`, `plan-2026-12-03-reel-mini-demo`) y los 8 de
redes (R1–R8): 48 → 36 piezas. Ulises los hace a mano y el agente no los toma en cuenta. `cargar_catalogo` además
omite (y cuenta como omitida) cualquier entrada con `formato: reel`.
