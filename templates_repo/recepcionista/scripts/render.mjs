// npm run render: valida content.json contra schema.json y genera dist/assistant.json
// (body para POST /assistant del API de Vapi, en la cuenta del cliente).
//   CONTENT_PATH=/ruta/content.json   contenido a usar (si no: content.json o el ejemplo)
//   OUT_PATH=/ruta/assistant.json     salida (por defecto dist/assistant.json)
//   --estricto                        falla si queda algún "[COMPLETAR]" (para entregar al cliente)
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { ROOT, findCompletar, loadContent, placeholdersPendientes, renderAssistant } from "../lib/render.mjs";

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

  const assistant = renderAssistant(data);
  const pendientes = placeholdersPendientes(assistant);
  if (pendientes.length) throw new Error(`Quedaron placeholders sin reemplazar: ${pendientes.join(", ")}`);

  const out = path.resolve(process.env.OUT_PATH || path.join(ROOT, "dist", "assistant.json"));
  mkdirSync(path.dirname(out), { recursive: true });
  writeFileSync(out, JSON.stringify(assistant, null, 2) + "\n");
  console.log(`OK: ${path.relative(process.cwd(), file) || file} -> ${path.relative(process.cwd(), out) || out}`);
} catch (err) {
  console.error(`ERROR: ${err.message}`);
  process.exit(1);
}
