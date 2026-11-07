# Marketing agent: finish Fase 12 + learning, no repeats, idea proposals

Branch `fase12/marketing/completar` (from `integracion`). Base spec: `docs/COLA.md` → "Fase 12" (12.R1, 12.I1, 12.M2, 12.P1, 12.M3, 12.Q) and `docs/IDEAS.md` → "Agente de marketing" (Fase 2: antisaturation).
Reference content (local only, git-excluded): `.tmp-mkt/plan/` (zip "baretta_plan_instagram_nov_dic_2026") and `.tmp-mkt/redes/` (zip "baretta_redes_30_dias": `src/content.json`, `src/calendario.md`, `src/render.py`, `src/reels.py`, rendered output in `out/`).

## Specs

- **S1** "generar mas contenido": the agent generates new pieces in formats **reel, carrusel e historia** (user answer: "Reels, carruseles e historias"). Finish the Fase 12 pipeline as specified in `docs/COLA.md`: render service (12.R1), Sonnet guion (12.I1), Celery pipeline + `RenderPieza` (12.M2), panel ficha with Generar/Rehacer, preview, download, Aprobar/Rechazar (12.P1), screen-recording upload (12.M3), e2e (12.Q). Historia = 1–4 stills 1080×1920, each with a sticker suggestion text (like `LEEME_stickers.md` / `INSTRUCTIVO_STICKERS.md`; free zone y≈1100–1450, brand strip y≥1580). Nothing is published automatically; Ulises uploads by hand.
- **S2** "sin repetir lo que ya se subio": every piece of both zips is loaded as `PiezaContenido` (user answer: "Subís las dos: cargo todo" → estado `programado`; plan nov–dic with its dates 2026-11-09…2026-12-05; redes 30 días without a fixed date, `semana` by its day number). New ideas and new guiones must not repeat any existing piece: existing pieces go into the LLM context and a deterministic similarity check rejects near-duplicates.
- **S3** "mantener la estetica de lo que hay generado": generated reels, carruseles and historias look like the zip renders (`.tmp-mkt/plan/*/0N.png`, `.tmp-mkt/redes/out/**`): `[ ESTUDIO BARETTA ]` mono label top-left, `0N / 0M` counter top-right, huge tight sans titles in `#F1EEE8` on `#24213A` with violet/amber radial glows, gradient-accent number (`1.`), big faint watermark number, thin divider, mono body text, `deslizá →` bottom-left on carrusel, ring-orb + "Baretta" signature bottom-right, "Ejemplo ilustrativo"/demo chip on illustrative UIs.
- **S4** "darle mayor importancia a lo que le va mejor SIN saturarlo": metrics loaded **by hand in the panel** per piece (user answer: "Los cargás a mano en el panel": likes, comentarios, guardados, compartidos, alcance, consultas). Antisaturation in code (IDEAS.md Fase 2): ~70% toward what performs best (pilar/formato/objetivo), ~30% exploring; never more than 2 consecutive pieces of the same tema; similarity block against the last N pieces; no conclusions before ~8 weeks of data (until then, balanced mix).
- **S5** "proponer nuevas ideas": weekly batch (user answer: "Una tanda semanal de ideas") — Haiku proposes ~5 ideas into the bank (`estado=idea`, `semana=banco`) following S4's mix and S2's no-repeat rule, Telegram notice. Spend through `core.costs`; off when `MARKETING_ACTIVO=false`.

Global rules (CLAUDE.md): zero real API calls in tests, every spend via `core.costs`, never invent clients/cases/metrics, migrations numbered per app, `MARKETING_ACTIVO=false` by default.

## Tasks

| ID | Specs | Route | Commit |
| --- | --- | --- | --- |
| T1 Contract: historia formato in `guion.schema.json` + `validar_guion`, `LLMClient.proponer_ideas` + fake + conformance, `MARKETING_IDEAS_POR_SEMANA`, CONTRATOS.md | S1, S5 | worker | 566f3ee |
| T2 Remotion: render server + Dockerfile + compose `render` (arm64) + `HttpPiezaRenderer`; Historia composition; aesthetic aligned to zips | S1, S3 | worker | ac22a0a |
| T3 LLM: `generate_guion` (Sonnet, prompt `guion_pieza.md`) + `proponer_ideas` (Haiku, prompt `ideas_marketing.md`) | S1, S2, S4, S5 | worker | 35fa58d |
| T4 Data: metric fields on `PiezaContenido` + migration; catalog of both zips (`apps/marketing/catalogo/*.json`) + `cargar_catalogo` command | S2, S4 | worker | 52e2953 |
| T5 Pipeline: `RenderPieza`, `generar_pieza`, aprobar/rechazar, cleanup; `estrategia.py` (ranking 70/30, antisaturation, similarity); weekly `proponer_ideas` task | S1, S2, S4, S5 | worker | 471a993 |
| T6 Panel: metrics form, Generar/Rehacer, status polling, preview, download, Aprobar/Rechazar, history, monthly spend, recording upload; ideas view | S1, S4, S5 | worker | 7bd55c9 |
| T8 Verifier fixes: guion near-duplicate check, enforce 70/30 in code, render destino under marketing/, generar double-click lock | S2, S4, S1 | worker | 814f58f |
| T9 No reels: agent never generates nor proposes reels; reels (catalog and hand-made) excluded from catalog load, no-repeat context, ranking, mix and ideas | S1, S2, S4, S5 | worker | T9 |
| T7 E2E `tests/e2e/test_flujo_fase12.py` + docs (COLA, CONTEXTO, decisiones, CLAUDE.md, IDEAS) | all | inline/worker | f65f6bc |

## Log

- **L1** (user, verbatim): "quiero que termines de implementar todo lo que queriamos armar para el tema de marketing, si te fijas en la carpeta de descargas, hay dos carpetas con contenido a subir a las redes, lo unico que necesito que haga el que se encarga de marketing es, generar mas contenido sin repetir lo que ya se subio, mantener la estetica de lo que hay generado, darle mayor importancia a lo que le va mejor SIN saturarlo y proponer nuevas ideas"
- **L2** (user answers): Métricas → "Los cargás a mano en el panel (Recomendado)"; Las 2 carpetas → "Subís las dos: cargo todo"; Formatos → "Reels, carruseles e historias"; Ideas nuevas → "Una tanda semanal de ideas (Recomendado)".
- **L3** Evidence: 12.R1/12.I1 worktrees have no useful work (start fresh). Zip renders were made with HTML + headless Chrome (`.tmp-mkt/redes/src/render.py`, `reels.py`), not Remotion; Remotion 12.M1 components approved 2026-10-30. Server is Oracle Ampere ARM (arm64). Untracked WIP `apps/marketing/remotion/src/piezas/ulisao3am/` + modified `Root.tsx`/`LICENCIAS.md` belong to Ulises: do not commit or revert them.
- **L4** T1–T4 done; full pytest EXIT=0, node 34/34. Arm64 render verified only under QEMU (pending real Ampere). RED not observed in T1–T4 (tests written after code).
- **L5** T5 471a993. Slice note: the runtime slice counter measures since origin/main (includes all unpushed integracion history); feature slices are one commit per task (T1–T5 each < ~1k lines incl. catalog JSON/tests).
- **L6** Independent verify (security escalation item 2): no blockers; S2 partial (generated guiones not checked for near-duplicates), S4 70/30 only advisory to Haiku; lows: render destino accepts any /media path, generar double-click race, recording 40 s not enforced without ffprobe, upload size checked after receipt. T7 f65f6bc. T8 opened for the S2/S4 gaps + destino + race.
- **L7** T8 814f58f: pytest EXIT=0, node 41/41. Open: arm64 real hardware, recording 40 s not enforced without ffprobe, upload size checked after receipt.
- **L8** (user, verbatim): "los reels no me gustan, pero hablo de los que ya tenia generados en las carpetas, asique necesito que la app no genere reels, esos los voy a hacer a mano, no van a ser tomados en cuenta. corregimos eso y dejamos todo en prod". S1 now: agent formats are carrusel and historia only (reels hand-made by Ulises, outside the agent). T9 reopened scope; then deploy to prod.
- **L9** T9 2fec385 merged to integracion (2edf111) and pushed to origin. Deploy blocked: SSH key ~/.ssh/oracle_ulisao has a passphrase and no agent is available to this session; Ulises runs the server steps.
- **L10** Deployed to prod (Oracle) by Ulises after the render image apt fix (7824c20: mirror list, ftp.br.debian.org first). Render healthy, catálogo cargado, MARKETING_ACTIVO=true.
