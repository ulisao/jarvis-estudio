# Mejoras: limpieza, archivos en el panel, bot y agentes para un estudio de una persona

Branch `mejoras/panel-bot` (from `integracion` 7824c20). Single user (Ulises) runs business, socials and dev.
Budget: USD 10/month Anthropic via `core.costs`; new agents use Haiku. Zero real API calls in tests.

## Specs

- **S1** Limpieza: "los pdfs dejalos, el resto borra todo" over the proposed list: root junk (done by parent: brag-output*, loose PNGs; PDF and `marca/` kept), **voz completa** (Vapi `apps/voice`, `web_widget/`, `/voice/` webhook, `/llamadas`, "Lo llamo después", voice alerts, call contracts/ports/fakes, `vapi` cost provider usage, voz local Whisper/Piper `compose.voice.yml` + `apps/personal/voice*`, env vars, e2e of fase 2/4 voice parts) and **Fábrica** (`apps/factory`, `templates_repo/`, `inspo/`, `/armar`, fábrica `/ig`, landing/brand prompts, builder compose, settings, beat purge). Drop their DB tables with migrations (keep historic migrations consistent; `ApiCost` historic rows stay). Docs updated (CLAUDE.md, CONTEXTO, guia).
- **S2** Archivos: "poder subir lo que corresponde a cada publicacion y tenerlo ahi, pq en mi pc tengo las carpetas pero esta todo desordenado" — scope "Publicaciones, proyectos y consultas". Attachments (multiple files, any of png/jpg/webp/mp4/mov/pdf/txt/md/srt/zip) on PiezaContenido, Proyecto and Consulta, stored ordered under MEDIA_ROOT, gallery/preview, download one or all (ZIP), delete; served only via staff views. Piece ficha: caption field with copy button. Command to import both Downloads zips into the catalog pieces (match folder ↔ `clave_catalogo`).
- **S3** "Bot te manda la publicación del día": at the scheduled time of a piece (fecha + hora), Ulisao sends its files + caption to Telegram; mark publicado with link from panel or bot; `/metricas <id> likes 40 guardados 5 …` loads metrics from the phone.
- **S4** "Vista Hoy + /hoy + embudo": one screen/command with what to post today, who to answer (leads/consultas waiting), what to collect (cobros due), tasks; funnel leads → consulta → presupuesto → proyecto → cobrado. Link Proyecto ↔ Contacto and Movimiento ↔ client.
- **S5** "Presupuestos PDF + cobros + horas": presupuesto from a consulta's PlanTrabajo as PDF with the studio aesthetic; cobros (installments, due dates, overdue, reminders); time tracking per proyecto (rentabilidad).
- **S6** "Agentes: seguimiento y revisión semanal": seguimiento detects leads/consultas without reply for X days and drafts a WhatsApp message (never sends); Sunday review: week numbers + 3 concrete suggestions. Plus monitor of client websites (uptime, alert when down). Haiku, `core.costs`, on/off settings.

## Tasks

| ID | Specs | Route | Commit |
| --- | --- | --- | --- |
| T1 Remove voice (Vapi + widget + local) with migrations | S1 | worker | f080c2d |
| T2 Remove Fábrica | S1 | worker (after T1) | f080c2d |
| T3 Attachments for pieza/proyecto/consulta + caption + import zips | S2 | worker | e33c393 |
| T4 Publicación del día by Telegram + publicado flow + /metricas | S3 | worker | a18baf4 |
| T5 Client links + Vista Hoy + /hoy + embudo | S4 | worker | 73129af |
| T6 Presupuestos PDF + cobros + horas | S5 | worker | 6dbf6da |
| T7 Agents: seguimiento, revisión semanal, monitor webs | S6 | worker | df802ce |
| T3b Verifier fixes for attachments: streamed ZIP, early size cap, on_commit file delete, importer size/symlink limits, security regression tests | S2 | worker | eef0782 |
| T8 Docs + full suite + deploy notes | all | inline | (this commit) |

## Log

- **L1** (user, verbatim): "quiero mejorar las cosas. son varios puntos asiq vamos charlando: 1- hacer limpieza del repositorio, se podria hacer limpieza de cosas que no se usan como el tema de la voz 2- quiero mejorar el panel, esta re lindo y todo pero creo que se podria mejorar mas aun, no hablo esteticamente sino de funcionalidad. por ejemplo poder subir lo que corresponde a cada publicacion y tenerlo ahi, pq en mi pc tengo las carpetas pero esta todo desordenado. 3- quiero que me propongas vos que podria agregar tanto al dashboard, como al bot, como otras funcionalidades o agentes que podriamos sumar para tener algo super pro, recorda que soy una sola persona manejando todo, negocio, redes, desarrollo, etc"
- **L2** (user answers): Limpieza → "los pdfs dejalos, el resto borra todo" (options: basura raíz, voz completa, fábrica); Archivos → "Publicaciones, proyectos y consultas"; Prioridades → "todas" (publicación del día + /metricas; vista Hoy + /hoy + embudo; presupuestos PDF + cobros + horas; agentes seguimiento y revisión semanal; monitor webs was part of the agents proposal).
- **L3** Parent deleted untracked root junk (brag-output*, 4.4 GB; two loose PNGs). Kept Plan_Instagram PDF and marca/. Notion stays (still used for personal areas). Ulises' uncommitted WIP (remotion src/piezas, Root.tsx, LICENCIAS.md, fonts, docs/decisiones.md line) must never be committed or reverted — always `git add` explicit paths.
- **L4** T1+T2 f080c2d: workers can't delete files (child safety); parent deleted 417 tracked files + untracked builds/ (172 MB). Suite EXIT=0. Leftovers kept on purpose: ApiCost 'vapi' choice, historic lead enums, 'voz desactivada' reply, sitio/index.html and contexto_estudio.json mention Vapi as a technology.
- **L5** T4 a18baf4 (suite EXIT=0). Independent verify of T3 (security, item 2): PASS, no blockers; advisories → T3b: ZIP built in memory (RAM risk), size checked after upload lands, file deleted even on rollback, importer without size cap / follows symlinks; video Range and PDF sandbox minor.
- **L7** (session 2026-11-08, user: "me quede sin tokens xdd segui donde quedaste ayer") T6 was complete but uncommitted. fpdf2 pulls Pillow, which switched apps/leads image download to the JPEG re-encode path and broke 7 leads tests that assumed raw bytes; fixed in tests only (autouse no-Pillow fixture + Pillow corrupt-image case). Suite 2058 passed, 1 skipped; makemigrations --check clean. Commit 6dbf6da. `.env.example` not readable by the agent (safety policy): its diff stays unstaged for Ulises to review (likely ESTUDIO_DATOS). Reminders for cobros only in the daily brief (no beat task).
- **L8** T6 verify (item 5, Pillow via fpdf2): PASS WITH ADVISORIES, no blockers; Pillow pinned 13.0.0 + stale comment fixed (a2b4bed); its two suggested tests already existed (test_cobros.py:57, test_instagram_photos.py:58). T7 df802ce: worker suite 2102 passed; parent added once-per-ISO-week cache guard to revision_semanal (RED observed, then GREEN; full suite EXIT=0). Consultas already `contactada` are not followed up (no timestamp). T8: deploy notes in docs/CONTEXTO.md "Qué sigue" item 6. Env template edits left to Ulises (agent cannot read it).
- **L9** Deployed: mejoras/panel-bot fast-forwarded into integracion and pushed (user chose "Merge a integracion y push"). Import on the server hit BadZipFile "differ" (garbled central-directory names with accents); fixed 97c3c74 + 044fa68 (extract by local header name), validated read-only against the real zips before push. Import result: redes 120 files/27 folders, plan 102 files/21 folders, 0 without piece. User: "listo todo".
- **L6** T3b eef0782, T5 73129af (suite EXIT=0 in worker run). Parent added htmx beforeSwap for 413 in base.html. Decision for T6 PDFs: pure-Python lib (no apt in the web image: Oracle build has trouble with deb.debian.org).
