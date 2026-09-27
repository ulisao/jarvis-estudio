// npm run render: valida content.json contra schema.json y genera dist/flow.json (importable en n8n).
//   CONTENT_PATH=/ruta/content.json   contenido a usar (si no: content.json o el ejemplo)
//   OUT_PATH=/ruta/flow.json          salida (por defecto dist/flow.json)
//   GRAPH_VERSION=v23.0               versión de la Graph API de Meta
//   --estricto                        falla si queda algún "[COMPLETAR]" (para entregar al cliente)
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { GRAPH_VERSION, ROOT, findCompletar, loadContent, placeholdersPendientes, renderFlow } from "../lib/render.mjs";

try {
  const { data, file, isExample } = loadContent();
  if (isExample) {
    console.warn("AVISO: no hay content.json; se usa content.example.json (comercio ficticio, solo para desarrollo).");
  }
  const completar = findCompletar(data);
  if (completar.length) {
    console.warn(`Campos con "[COMPLETAR]" (revisar antes de entregar):\n  - ${completar.join("\n  - ")}`);
    if (process.argv.includes("--estricto")) throw new Error("--estricto no admite campos [COMPLETAR].");
  }

  const flow = renderFlow(data, { graphVersion: process.env.GRAPH_VERSION || GRAPH_VERSION });
  const pendientes = placeholdersPendientes(flow);
  if (pendientes.length) throw new Error(`Quedaron placeholders sin reemplazar: ${pendientes.join(", ")}`);

  const out = path.resolve(process.env.OUT_PATH || path.join(ROOT, "dist", "flow.json"));
  mkdirSync(path.dirname(out), { recursive: true });
  writeFileSync(out, JSON.stringify(flow, null, 2) + "\n");
  console.log(`OK: ${path.relative(process.cwd(), file) || file} -> ${path.relative(process.cwd(), out) || out}`);
} catch (err) {
  console.error(`ERROR: ${err.message}`);
  process.exit(1);
}
